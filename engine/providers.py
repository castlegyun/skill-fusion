"""One approved model turn per call. No retries, model fallbacks or SDK tools.

The local launch boundary is engine.confinement: a native CLI, not Python,
may use its own subscription. Command options are fixed and local profiles
are never read here. The trial-only Gemini key stays in the HTTP header.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Callable

import httpx

from .claude_diagnostics import claude_summary
from .schemas import ClaudeResponseDiagnostic, Error, ModelRequest, ModelResult, Usage

ROOT = Path(__file__).absolute().parents[1]
DEFAULT_MODELS = {"claude_cli": "claude-haiku-5-5", "codex_cli": "gpt-6.3-astra"}
_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
_ERRORS = {
    "consent_required": "외부 모델로 보내기 전에 실험 계획 승인이 필요합니다.",
    "isolation_unverified": "로컬 CLI의 접근 범위와 격리 설정을 먼저 확인하세요.",
    "free_unverified": "이 모델의 무료 한도 및 추가 과금 차단을 확인하세요.",
    "missing_key": "서버에 Gemini API 키가 설정되지 않았습니다.",
    "auth": "모델 인증 또는 접근 권한을 확인하세요.",
    "rate_limit": "모델 사용 한도에 도달했습니다. 한도 회복 후 재개하세요.",
    "provider_unavailable": "모델을 실행할 수 없습니다. 설치 또는 서비스 상태를 확인하세요.",
    "tool_use_detected": "모델 응답에서 구조화된 도구 신호가 보여 실험에서 제외했습니다.",
    "turn_count_unverified": "한 번의 모델 응답인지 확인할 수 없어 미판정으로 남겼습니다.",
    "schema": "입력 형식 또는 모델의 최종 응답이 허용 범위를 벗어났습니다.",
    "timeout": "모델 응답이 제한 시간을 넘었습니다. 전송 여부를 확인하세요.",
}


def failure(code: str, *, unknown=False, retryable=False, usage=None) -> ModelResult:
    return ModelResult(
        status="unknown" if unknown else "failed",
        error=Error(code=code, message=_ERRORS[code], retryable=retryable and not unknown),
        usage=usage or Usage(),
    )


def build_cli(provider: str, model_id: str, cwd: Path, *, append_no_tools=False) -> list[str]:
    """Static argv only. Never put prompt text, API keys or secrets in argv."""
    if provider not in DEFAULT_MODELS or not _MODEL.fullmatch(model_id):
        raise ValueError("invalid CLI or model ID")
    if provider == "claude_cli":
        argv = [
            "claude", "-p", "--setting-sources", "project", "--output-format", "json",
            "--model", model_id, "--safe-mode", "--no-session-persistence", "--tools", "",
            "--strict-mcp-config", "--system-prompt-snapshot", "off", "--permission-prompts",
            "none", "--disallowedTools", "Bash", "Read", "Write", "Edit", "Glob", "Grep",
            "WebFetch", "WebSearch", "Agent", "mcp__*",
        ]
        if append_no_tools:
            argv.extend(["--append-system-prompt", "도구를 쓰지 말고 편집한 글만 출력"])
        return argv
    if append_no_tools:
        raise ValueError("Claude dev diagnostic only")
    scratch = (cwd.parent / "local").as_posix()
    options = [
        "features.shell_tool=false", "features.view_image=false", "features.multi_agent=false",
        "features.apps=false", "features.remote_plugin=false", "web_search=disabled",
        "project_doc_max_bytes=0", "skills.include_instructions=false", "history.persistence=none",
        f"sqlite_home={scratch}", f"log_dir={scratch}",
    ]
    argv = [
        "codex", "exec", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
        "-s", "read-only", "-C", str(cwd), "-m", model_id, "--ephemeral", "--json",
    ]
    for option in options:
        argv.extend(["-c", option])
    return [*argv, "-"]


def cli_cap(provider: str, base: int) -> int:
    """Claude CLI counts long hidden output; a low cap makes it auto-continue into a
    second turn, which is then rejected as turn_count_unverified. Others keep base."""
    return 8192 if provider == "claude_cli" else base


def _env(req: ModelRequest, scratch: Path) -> dict[str, str]:
    # Let only the native CLI discover its own normal sign-in. No API keys,
    # cloud profiles, endpoint overrides, proxies, debugging or startup hooks.
    names = ("PATH", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "HOME",
             "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA")
    env = {name: os.environ[name] for name in names if name in os.environ}
    env.update(TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch),
               XDG_CACHE_HOME=str(scratch), NO_COLOR="1", LANG="C.UTF-8")
    if req.provider == "claude_cli":
        env.update(CLAUDE_CODE_MAX_OUTPUT_TOKENS=str(req.max_output_tokens),
                   CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_UPDATES="1",
                   CLAUDE_CODE_SKIP_PROMPT_HISTORY="1")
    return env


def _count(data: dict, field: str) -> int | None:
    value = data.get(field)
    if value is not None and (type(value) is not int or not 0 <= value <= 2**63 - 1):
        raise ValueError("invalid token count")
    return value


def _usage(model, inputs, outputs) -> Usage:
    if model is not None and not _MODEL.fullmatch(model):
        raise ValueError("invalid provider model ID")
    # Only after the operator verified zero *additional* charges. An API
    # equivalent estimate in a subscription CLI response is not an invoice.
    return Usage(model_id=model, input_tokens=inputs, output_tokens=outputs, cost_usd=0)


def _final(text, usage: Usage, cap: int) -> ModelResult:
    if (not isinstance(text, str) or not text.strip()
            or (usage.output_tokens is not None and usage.output_tokens > cap)):
        return failure("schema", usage=usage)
    return ModelResult(output=text, usage=usage)


def _cli_error(raw: bytes) -> ModelResult:
    # Only return allowlisted diagnostics; vendor errors may echo prompts,
    # event streams, reasoning, file names or authentication details.
    lower = raw.lower()
    if re.search(rb"\b(401|403)\b", lower) or any(s in lower for s in (
        b"unauthorized", b"authentication", b"invalid api key", b"not logged in",
        b"please log in", b"sign in to", b"login required", b"run codex login",
    )):
        return failure("auth")
    if re.search(rb"\b429\b", lower) or any(s in lower for s in (
        b"rate limit", b"rate_limit", b"usage limit", b"quota",
    )):
        return failure("rate_limit")
    return failure("provider_unavailable", unknown=True)


def _tool_trace(data) -> bool:
    """Inspect structured metadata, never reinterpret the model's prose as events."""
    if isinstance(data, list):
        return any(map(_tool_trace, data))
    if not isinstance(data, dict):
        return False
    kind = data.get("type", "")
    if kind in ("tool_use", "tool_result", "function_call", "function_response",
                "command_execution", "file_change", "web_search", "server_tool_use",
                "mcp_tool_use", "mcp_tool_result", "code_execution", "custom_tool_call",
                "mcp_tool_call", "tool_call", "web_search_call", "computer_call"):
        return True
    if data.get("stop_reason") in ("tool_use", "tool_calls"):
        return True
    if any(data.get(k) for k in (
        "tool_calls", "tool_use_id", "permission_denials", "web_search_requests",
        "tool_call", "tools_used", "toolCalls", "tool_use", "function_call",
        "web_fetch_requests", "webSearchRequests", "functionCall", "toolUse",
    )):
        return True
    if kind in ("item.started", "item.updated", "item.completed"):
        if data.get("item", {}).get("type") not in ("agent_message", "reasoning"):
            return True
    return any(_tool_trace(v) for v in data.values())


def _stream_tool_trace(raw: bytes) -> bool:
    """CLI diagnostic streams can mix JSON or JSONL with non-JSON status lines."""
    if not raw:
        return False
    try:
        return _tool_trace(json.loads(raw))
    except ValueError:
        for line in raw.splitlines():
            try:
                if _tool_trace(json.loads(line)):
                    return True
            except ValueError:
                continue
    return False


def _claude(raw: bytes, cap: int) -> ModelResult:
    data = json.loads(raw)
    if data.get("is_error") or data.get("subtype", "").startswith("error"):
        return _cli_error(raw)
    if data.get("type") != "result" or data.get("subtype") != "success":
        return failure("schema")
    if type(data.get("num_turns")) is not int or data["num_turns"] != 1:
        return failure("turn_count_unverified")
    counters = data.get("usage", {})
    inputs = _count(counters, "input_tokens")
    if inputs is not None:
        for key in ("cache_creation_input_tokens", "cache_read_input_tokens"):
            inputs += _count(counters, key) or 0
    models = data.get("modelUsage", {})
    actual = next(iter(models)) if len(models) == 1 else data.get("model")
    usage = _usage(actual, inputs, _count(counters, "output_tokens"))
    return _final(data.get("result"), usage, cap)


def _codex(raw: bytes, cap: int) -> ModelResult:
    text = actual = usage = None
    for line in raw.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        kind = event["type"]
        if kind in ("error", "turn.failed"):
            return _cli_error(line)
        if kind in ("thread.started", "turn.started", "turn.completed"):
            actual = event.get("model", event.get("model_id", actual))
        if kind in ("item.started", "item.completed", "item.updated"):
            item = event["item"]
            if kind == "item.completed" and item["type"] == "agent_message":
                text = item.get("text")
        if kind == "turn.completed":
            if usage is not None:
                return failure("isolation_unverified", unknown=True)
            counters = event.get("usage", {})
            usage = _usage(actual, _count(counters, "input_tokens"), _count(counters, "output_tokens"))
    if usage is None:
        return failure("schema", unknown=True)
    return _final(text, usage, cap)


def _cli(req: ModelRequest, *, claude_observer: Callable[[dict], None] | None = None,
         claude_fixture: str | None = None, append_no_tools=False) -> ModelResult:
    if (os.getenv("RENDER") or os.getenv("SKILL_FUSION_DEPLOYED") == "1"
            or os.getenv("SKILL_FUSION_LOCAL_CLI") != "1"
            or os.getenv(f"{req.provider.upper()}_VERIFIED") != "1"):
        return failure("isolation_unverified")
    model = req.model_id or DEFAULT_MODELS[req.provider]
    if not _MODEL.fullmatch(model):
        return failure("schema")
    try:
        from .confinement import run_cli
    except ImportError:
        return failure("isolation_unverified")
    base = ROOT / "tmp"
    base.mkdir(exist_ok=True)
    info = base.lstat()
    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return failure("isolation_unverified")
    with TemporaryDirectory(dir=base, prefix="sf-") as session:
        cwd, scratch = Path(session) / "cwd", Path(session) / "local"
        cwd.mkdir()
        scratch.mkdir()
        try:
            completed = run_cli(
                build_cli(req.provider, model, cwd, append_no_tools=append_no_tools),
                cwd=cwd, env=_env(req, scratch),
                input=req.prompt.encode("utf-8"), timeout=req.timeout_s,
                **({"allow_dev_append": True} if append_no_tools else {}),
            )
        except PermissionError:
            return failure("isolation_unverified")
        except FileNotFoundError:
            return failure("provider_unavailable")
        except subprocess.TimeoutExpired:
            return failure("timeout", unknown=True)
        stdout, stderr = completed.stdout or b"", completed.stderr or b""
        structured = _stream_tool_trace(stdout) or _stream_tool_trace(stderr)
        if structured:
            result = failure("tool_use_detected")
        elif completed.returncode:
            result = _cli_error(stderr + b"\n" + stdout)
        else:
            parse = _claude if req.provider == "claude_cli" else _codex
            result = parse(stdout, req.max_output_tokens)
        if claude_observer is not None or (req.provider == "claude_cli" and req.role == "edit"
                                            and result.status != "success"):
            summary = claude_summary(stdout, tool_trace=structured, fixture=claude_fixture)
            if req.role == "edit" and result.status != "success":
                result.claude_diagnostic = ClaudeResponseDiagnostic(**{
                    k: summary[k] for k in ClaudeResponseDiagnostic.model_fields
                })
            if claude_observer is not None:
                claude_observer(summary)
        return result


def gemini_trial_ready() -> bool:
    """Config presence, not a live key, quota, or terms check."""
    model = os.getenv("GEMINI_MODEL", "")
    return bool(os.getenv("GEMINI_API_KEY", "").strip()
                and os.getenv("GEMINI_FREE_VERIFIED") == "1"
                and model.startswith("gemini-")
                and _MODEL.fullmatch(model))


_JUDGE_READABILITY = {"type": "INTEGER", "minimum": 1, "maximum": 5}
_GEMINI_JUDGE_SCHEMAS = {
    "original": {
        "type": "OBJECT",
        "properties": {
            "semantic_passed": {"type": "BOOLEAN"},
            "readability": _JUDGE_READABILITY,
            "evidence": {"type": "ARRAY", "items": {"type": "STRING"}, "minItems": "1", "maxItems": "4"},
        },
        "required": ["semantic_passed", "readability", "evidence"],
    },
    "rubric-only": {
        "type": "OBJECT",
        "properties": {
            "readability": _JUDGE_READABILITY,
            "criteria": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "properties": {
                        "category": {"type": "STRING", "enum": ["must_keep_meaning", "must_not_add"]},
                        "index": {"type": "INTEGER", "minimum": 1},
                        "status": {"type": "STRING", "enum": ["\uC9C0\uD0B4", "\uC704\uBC18"]},
                        "evidence": {"type": "STRING"},
                    },
                    "required": ["category", "index", "status", "evidence"],
                },
            },
            "notes": {"type": "ARRAY", "items": {"type": "STRING"}, "maxItems": "4"},
        },
        "required": ["readability", "criteria", "notes"],
    },
}


def _gemini(req: ModelRequest) -> ModelResult:
    key = os.getenv("GEMINI_API_KEY", "").strip()
    if not key:
        return failure("missing_key")
    model = os.getenv("GEMINI_MODEL", "")
    if (os.getenv("GEMINI_FREE_VERIFIED") != "1" or not model.startswith("gemini-")
            or not _MODEL.fullmatch(model) or (req.model_id and req.model_id != model)):
        return failure("free_unverified")
    if key in model or key in req.prompt:
        return failure("schema")
    # No SDK retries, redirects, inherited proxy or API key in the URL.
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [{"text": req.prompt}]}],
        "generationConfig": {"maxOutputTokens": req.max_output_tokens, "candidateCount": 1},
    }
    if req.role == "judge" and req.judge_schema is not None:
        body["generationConfig"].update(
            responseMimeType="application/json", responseSchema=_GEMINI_JUDGE_SCHEMAS[req.judge_schema],
        )
    with httpx.Client(timeout=req.timeout_s, trust_env=False, follow_redirects=False) as client:
        response = client.post(url, headers={"x-goog-api-key": key}, json=body)
    if response.status_code in (401, 403) or (
        response.status_code == 400 and b"API_KEY_INVALID" in response.content
    ):
        return failure("auth")
    if response.status_code == 429:
        return failure("rate_limit")
    if response.status_code != 200:
        return failure("provider_unavailable", unknown=response.status_code >= 500)
    data = response.json()
    if _tool_trace(data):
        return failure("tool_use_detected")
    counters = data.get("usageMetadata", {})
    outputs = _count(counters, "candidatesTokenCount")
    if outputs is not None:
        outputs += _count(counters, "thoughtsTokenCount") or 0
    actual = data.get("modelVersion")
    if actual and key in actual:
        return failure("schema")
    usage = _usage(actual, _count(counters, "promptTokenCount"), outputs)
    candidates = data.get("candidates", [])
    if len(candidates) != 1 or candidates[0].get("finishReason") != "STOP":
        return failure("schema", usage=usage)
    parts = candidates[0]["content"]["parts"]
    text = "".join(part["text"] for part in parts if not part.get("thought"))
    if key in text:
        return failure("schema", usage=usage)
    return _final(text, usage, req.max_output_tokens)


def invoke(req: ModelRequest, *, claude_observer: Callable[[dict], None] | None = None,
           claude_fixture: str | None = None, append_no_tools=False) -> ModelResult:
    """One attempt. Only the explicit local d2 helper requests a masked trace."""
    start = monotonic()
    try:
        if not req.approved:
            result = failure("consent_required")
        elif (claude_observer is not None or claude_fixture is not None or append_no_tools) and (
            req.provider != "claude_cli" or req.role != "edit" or claude_observer is None
        ):
            result = failure("schema")
        elif req.provider == "gemini":
            result = _gemini(req)
        else:
            result = _cli(req, claude_observer=claude_observer, claude_fixture=claude_fixture,
                          append_no_tools=append_no_tools)
    except (httpx.TimeoutException, TimeoutError):
        result = failure("timeout", unknown=True)
    except httpx.ConnectError:
        result = failure("provider_unavailable", retryable=True)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        result = failure("schema")
    except Exception:
        # Never log or serialize raw library, process or network errors.
        result = failure("provider_unavailable", unknown=True)
    result.duration_ms = int((monotonic() - start) * 1000)
    return result
