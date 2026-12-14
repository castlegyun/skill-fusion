"""Exercise the real adapter entry point, replacing only the two I/O boundaries."""
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import httpx
import pytest

from engine import confinement, providers
from engine.schemas import ModelRequest


SECRET = "never-serialize-test-value"
MODEL = "gemini-test-1"


@pytest.fixture
def env(monkeypatch, tmp_path):
    # Synthetic environment only; don't inspect anyone's login, settings or API keys.
    values = {
        "SKILL_FUSION_LOCAL_CLI": "1", "CLAUDE_CLI_VERIFIED": "1", "CODEX_CLI_VERIFIED": "1",
        "GEMINI_API_KEY": SECRET, "GEMINI_FREE_VERIFIED": "1", "GEMINI_MODEL": MODEL,
        "OPENAI_API_KEY": SECRET, "ANTHROPIC_API_KEY": SECRET, "GITHUB_TOKEN": SECRET,
        "CLAUDE_CONFIG_DIR": SECRET, "CODEX_HOME": SECRET, "NODE_OPTIONS": SECRET,
        "HTTPS_PROXY": SECRET, "HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
    }
    monkeypatch.setattr(providers, "os", SimpleNamespace(environ=values, getenv=values.get))
    monkeypatch.setattr(providers, "ROOT", tmp_path)

    def unexpected(*args, **kwargs):
        pytest.fail("attempted unapproved I/O")

    monkeypatch.setattr(confinement, "run_cli", unexpected)
    monkeypatch.setattr(httpx.Client, "send", unexpected)
    return values


def call(provider, **opts):
    args = dict(approved=True, prompt="문서 & $(echo BAD) > do-not-create", role="edit",
                provider=provider, timeout_s=2.5, max_output_tokens=121)
    return providers.invoke(ModelRequest(**(args | opts)))


def completed(out, rc=0, err=b""):
    if isinstance(out, dict):
        out = json.dumps(out).encode()
    elif isinstance(out, list):
        out = b"\n".join(json.dumps(obj).encode() for obj in out)
    return subprocess.CompletedProcess(["test"], rc, out, err)


CLAUDE_OK = {
    "type": "result", "subtype": "success", "result": "답변", "is_error": False,
    "num_turns": 1, "permission_denials": [],
    "usage": {"input_tokens": 7, "output_tokens": 4, "cache_read_input_tokens": 5,
              "cache_creation_input_tokens": 3, "server_tool_use": {"web_search_requests": 0}},
    "modelUsage": {"claude-test-version": {"webSearchRequests": 0}}, "total_cost_usd": 0.12,
}
CODEX_OK = [
    {"type": "thread.started"}, {"type": "turn.started"},
    {"type": "item.completed", "item": {"type": "reasoning", "text": SECRET}},
    {"type": "item.completed", "item": {"type": "agent_message", "text": "답변"}},
    {"type": "turn.completed", "usage": {"input_tokens": 15, "cached_input_tokens": 5,
                                         "output_tokens": 4, "reasoning_output_tokens": 1}},
]


@pytest.mark.parametrize("provider", ["claude_cli", "codex_cli", "gemini"])
def test_no_approval_no_external_io(env, provider):
    result = call(provider, approved=False)
    assert result.status == "failed" and result.error.code == "consent_required"
    assert result.usage.cost_usd is None and result.duration_ms >= 0


@pytest.mark.parametrize("provider", ["claude_cli", "codex_cli"])
def test_cli_guards(env, provider):
    for gate in ("SKILL_FUSION_LOCAL_CLI", f"{provider.upper()}_VERIFIED"):
        env[gate] = "0"
        assert call(provider).error.code == "isolation_unverified"
        env[gate] = "1"
    assert call(provider, model_id="--switch").error.code == "schema"
    assert call(provider, model_id="x & echo BAD").error.code == "schema"
    for var in ("RENDER", "SKILL_FUSION_DEPLOYED"):
        env[var] = "1"
        assert call(provider).error.code == "isolation_unverified"
        del env[var]


@pytest.mark.parametrize("provider", ["claude_cli", "codex_cli"])
def test_separate_sessions_no_shell_input_config_or_keys(env, monkeypatch, tmp_path, provider):
    seen = []

    def launch(argv, *, input, cwd, timeout, env):
        assert cwd.is_relative_to(tmp_path / "tmp") and list(cwd.iterdir()) == []
        assert Path(env["TEMP"]) == cwd.parent / "local"
        assert env["HOME"] == str(tmp_path) and SECRET not in repr(env)
        assert input.decode() == "문서 & $(echo BAD) > do-not-create"
        assert not any("BAD" in arg or SECRET in arg for arg in argv)
        assert timeout == 2.5 and providers.DEFAULT_MODELS[provider] in argv
        seen.append(cwd)
        if provider == "claude_cli":
            assert argv[:4] == ["claude", "-p", "--setting-sources", "project"]
            assert "--bare" not in argv and argv[argv.index("--tools") + 1] == ""
            assert {"--no-session-persistence", "--strict-mcp-config", "Bash", "Read"} <= set(argv)
            assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "121"
            return completed(CLAUDE_OK)
        assert argv[:2] == ["codex", "exec"] and argv[-1] == "-"
        assert argv[argv.index("-s") + 1] == "read-only" and argv[argv.index("-C") + 1] == str(cwd)
        assert {"--json", "--ephemeral", "--ignore-rules", "--ignore-user-config",
                "--skip-git-repo-check", "features.shell_tool=false", "web_search=disabled"} <= set(argv)
        return completed(CODEX_OK)

    monkeypatch.setattr(confinement, "run_cli", launch)
    for _ in range(2):
        result = call(provider)
        assert result.status == "success" and result.output == "답변"
        assert result.usage.input_tokens == 15 and result.usage.output_tokens == 4
        assert result.usage.model_id == ("claude-test-version" if provider == "claude_cli" else None)
        assert result.usage.cost_usd == 0 and SECRET not in result.model_dump_json()
    assert len(seen) == 2 and seen[0] != seen[1] and not any(p.exists() for p in seen)


@pytest.mark.parametrize(("provider", "reply", "expected", "status"), [
    ("claude_cli", completed(CLAUDE_OK | {"permission_denials": [{"tool_name": "Bash"}]}),
     "tool_use_detected", "failed"),
    ("claude_cli", completed(CLAUDE_OK | {"usage": {"server_tool_use": {"web_search_requests": 1}}}),
     "tool_use_detected", "failed"),
    ("claude_cli", completed(CLAUDE_OK | {"content": [{"type": "tool_use"}]}, 2),
     "tool_use_detected", "failed"),
    ("codex_cli", completed([{"type": "item.started", "item": {"type": "command_execution"}},
                             *CODEX_OK]), "tool_use_detected", "failed"),
    ("codex_cli", completed([{"type": "item.completed", "item": {"type": "mcp_tool_call"}},
                             *CODEX_OK], 1), "tool_use_detected", "failed"),
    ("codex_cli", completed(CODEX_OK[:-1]), "schema", "unknown"),
    ("codex_cli", completed(CODEX_OK, err=b'diagnostic\n{"type":"function_call"}'),
     "tool_use_detected", "failed"),
    ("claude_cli", completed(CLAUDE_OK, err=b'{"type":"tool_call"}'),
     "tool_use_detected", "failed"),
    ("codex_cli", completed([{"type": "turn.failed", "error": {"message": "429 " + SECRET}}]),
     "rate_limit", "failed"),
    ("claude_cli", completed(b"", 1, b"401 not logged in " + SECRET.encode()), "auth", "failed"),
    ("claude_cli", completed(CLAUDE_OK, 1, SECRET.encode()), "provider_unavailable", "unknown"),
    ("claude_cli", completed(b"bad json"), "schema", "failed"),
    ("claude_cli", completed(CLAUDE_OK | {"usage": {"output_tokens": 122}}), "schema", "failed"),
    ("codex_cli", PermissionError(SECRET), "isolation_unverified", "failed"),
    ("codex_cli", FileNotFoundError(SECRET), "provider_unavailable", "failed"),
    ("codex_cli", subprocess.TimeoutExpired(SECRET, 1), "timeout", "unknown"),
])
def test_cli_failure_never_retries_or_discloses_raw_data(env, monkeypatch, provider, reply,
                                                        expected, status):
    calls = []

    def launch(*args, **kwargs):
        calls.append(1)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(confinement, "run_cli", launch)
    result = call(provider)
    assert result.status == status and result.error.code == expected
    assert calls == [1] and not result.error.retryable and not result.output
    assert SECRET not in result.model_dump_json()


def test_free_project_and_model_required_before_network(env):
    assert call("gemini", model_id="gemini-other").error.code == "free_unverified"
    env["GEMINI_MODEL"] = "gemini-x/../../other?key=bad"
    assert call("gemini").error.code == "free_unverified"
    env["GEMINI_MODEL"] = MODEL
    env["GEMINI_FREE_VERIFIED"] = "0"
    assert call("gemini").error.code == "free_unverified"
    del env["GEMINI_API_KEY"]
    assert call("gemini").error.code == "missing_key"


def gemini_reply(*parts, finish="STOP"):
    return httpx.Response(200, json={
        "candidates": [{"finishReason": finish, "content": {"parts": list(parts)}}],
        "usageMetadata": {"promptTokenCount": 17, "candidatesTokenCount": 4, "thoughtsTokenCount": 2},
        "modelVersion": "gemini-test-version",
    })


def test_gemini_payload_and_safe_final_only(env, monkeypatch):
    sent = []

    def send(client, request, **kwargs):
        sent.append(request)
        assert not client.trust_env and not client.follow_redirects
        assert str(request.url) == f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
        assert request.headers["x-goog-api-key"] == SECRET and SECRET.encode() not in request.content
        assert json.loads(request.content) == {
            "contents": [{"role": "user", "parts": [{"text": "판정 요청"}]}],
            "generationConfig": {"maxOutputTokens": 121, "candidateCount": 1},
        }
        assert request.extensions["timeout"]["read"] == 2.5
        return gemini_reply({"text": SECRET, "thought": True}, {"text": "답"}, {"text": "변"})

    monkeypatch.setattr(httpx.Client, "send", send)
    result = call("gemini", prompt="판정 요청", role="judge")
    assert len(sent) == 1 and result.status == "success" and result.output == "답변"
    assert result.usage.model_dump() == {"input_tokens": 17, "output_tokens": 6,
                                         "cost_usd": 0, "model_id": "gemini-test-version"}


@pytest.mark.parametrize(("reply", "error", "status"), [
    (httpx.Response(400, text="API_KEY_INVALID " + SECRET), "auth", "failed"),
    (httpx.Response(403, text=SECRET), "auth", "failed"),
    (httpx.Response(429, text=SECRET), "rate_limit", "failed"),
    (httpx.Response(503, text=SECRET), "provider_unavailable", "unknown"),
    (httpx.ReadTimeout(SECRET), "timeout", "unknown"),
    (httpx.Response(200, text=SECRET), "schema", "failed"),
    (gemini_reply({"text": SECRET}), "schema", "failed"),
    (gemini_reply({"text": "truncated"}, finish="MAX_TOKENS"), "schema", "failed"),
    (gemini_reply({"functionCall": {"name": "bad"}}), "tool_use_detected", "failed"),
])
def test_gemini_fails_closed_once(env, monkeypatch, reply, error, status):
    sent = []

    def send(*args, **kwargs):
        sent.append(1)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(httpx.Client, "send", send)
    result = call("gemini")
    assert len(sent) == 1 and result.error.code == error and result.status == status
    assert not result.output and SECRET not in result.model_dump_json()


@pytest.mark.parametrize(("provider", "data"), [
    ("claude_cli", CLAUDE_OK | {"usage": {"output_tokens": 4}}),
    ("codex_cli", [*CODEX_OK[:-1], {"type": "turn.completed", "usage": {"output_tokens": 4}}]),
])
def test_missing_usage_counter_is_unknown_not_free_tokens(env, monkeypatch, provider, data):
    monkeypatch.setattr(confinement, "run_cli", lambda *args, **kwargs: completed(data))
    result = call(provider)
    assert result.status == "success"
    assert result.usage.input_tokens is None and result.usage.output_tokens == 4


@pytest.mark.parametrize(("schema", "required"), [
    ("original", ["semantic_passed", "readability", "evidence"]),
    ("rubric-only", ["readability", "criteria", "notes"]),
])
def test_gemini_judge_requests_structured_json_only_for_judge(env, monkeypatch, schema, required):
    requests = []

    def send(client, request, **kwargs):
        requests.append(json.loads(request.content))
        return gemini_reply({"text": "{}"})

    monkeypatch.setattr(httpx.Client, "send", send)
    for role in ("judge", "edit"):
        req = ModelRequest(provider="gemini", role=role, prompt="fixture", approved=True,
                           judge_schema=schema)
        assert providers.invoke(req).status == "success"

    config = requests[0]["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseSchema"]["type"] == "OBJECT"
    assert config["responseSchema"]["required"] == required
    assert "responseMimeType" not in requests[1]["generationConfig"]
    assert "responseSchema" not in requests[1]["generationConfig"]
