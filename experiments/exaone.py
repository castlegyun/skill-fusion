"""Personal, opt-in K-EXAONE experiment, not a Skill Fusion app provider."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from time import monotonic

import httpx

from checks.evaluation import run_checks
from engine.providers import _count, _tool_trace
from engine.runner import render_edit_prompt
from engine.schemas import Error, ModelResult, Usage
from evals.cases import load_cases

MODEL = "k-exaone"
ENDPOINT = "https://api.exaone.ai/v1/chat/completions"
EFFORT = "low"
CAP = 2048
ATTEMPTS = 6
TIMEOUT = 60
GOAL = "수치·URL·인용·제한 조건은 유지하고 기술 문서를 초보자도 쉽게 읽도록 편집해 줘."
DEV = "evals/dev.yaml"
DEV_SHA = "761474add9d6645370bac4171ecf8109ab3bd3d302b3692ccad5a68fe21f03a1"
PINS = "runs/public/candidates.json"
PINS_SHA = "db7e11fd707881929a14c21c440c26f539c4e4bd08cc45e64a721b610a901cab"
PIN = "https://github.com/arjunprabhulal/agent-skills/blob/42dd24080fce6d731d00e2a1134f398c3da4171b/skills/docs/plain-language/SKILL.md"
PIN_SHA = "5e146a79331ef0bab7a5d41e3735327d77e41fad51ba1cd2cb9eb0db578ee9e8"
ROOT = Path(__file__).absolute().parents[1]
RESULT = "runs/private/exaone-dev-v2-low.json"
PROBE = "runs/private/exaone-dev-v2-low-d1-mit-probe.json"
TOKEN_LIKE = re.compile(r"(?i)(?:AIza[0-9A-Za-z_-]{30,}|sk-(?:ant-|proj-)?[0-9A-Za-z_-]{20,}|gh[pousr]_[0-9A-Za-z_-]{20,}|bearer\s+[a-z0-9._-]{15,})")
ERRORS = {
    "consent_required": "소유자의 별도 공개 자료 전송 승인과 무료 확인이 필요합니다.",
    "local_only": "소유자 개인용 로컬 실험 전용입니다.",
    "missing_key": "소유자의 프로세스 환경에 키가 없습니다.",
    "auth": "인증·접근에 실패했습니다. 만료 여부와 권한을 확인하세요.",
    "rate_limit": "제공자 요청 한도에 도달해 중단했습니다.",
    "tool_use_detected": "금지된 도구 신호가 있어 결과를 제외했습니다.",
    "schema": "완전한 최종 텍스트를 확인하지 못했습니다.",
    "timeout": "응답 시간 초과. 자동 재전송하지 않습니다.",
    "provider_unavailable": "제공자 응답을 확인하지 못했습니다.",
}


def _localized() -> bool:
    return (os.getenv("SKILL_FUSION_MODE", "local") == "local"
            and not any(os.getenv(k) for k in ("RENDER", "RENDER_SERVICE_ID"))
            and os.getenv("SKILL_FUSION_DEPLOYED") != "1")


def _safe(relative: str, *, make_dirs=False) -> Path:
    p = ROOT
    for part in ("", *Path(relative).parts):
        if part:
            if ":" in part or part in {".", "..", "/", "\\"} or "/" in part:
                raise ValueError("EXAONE exercise paths must remain local")
            p = p / part
        try:
            item = p.lstat()
        except FileNotFoundError:
            if not make_dirs:
                raise
            p.mkdir()
            item = p.lstat()
        if stat.S_ISLNK(item.st_mode) or getattr(item, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("EXAONE exercise forbids linked inputs and outputs")
    return p


def _exercises():
    if sha256(_safe(DEV).read_bytes()).hexdigest() != DEV_SHA:
        raise ValueError("fixed synthetic development set changed")
    b = _safe(PINS).read_bytes()
    if sha256(b).hexdigest() != PINS_SHA:
        raise ValueError("verified public shortlist changed")
    candidate = next(x for x in json.loads(b) if x["url"] == PIN)
    skill = candidate["content"]
    if (candidate["license_id"] != "MIT" or candidate["license_status"] != "allowed"
            or sha256(skill.encode()).hexdigest() != PIN_SHA):
        raise ValueError("public MIT original not verified")
    dev = load_cases("dev")
    if [c.case_id for c in dev] != ["d1", "d2", "d3"]:
        raise ValueError("fixed dev exercises only")
    for i, case in enumerate(dev):
        variants = [("none", ""), ("plain-language", skill)]
        if i % 2:
            variants.reverse()
        for name, text in variants:
            instruction = f"{case.instruction}\n공통 편집 목표: {GOAL}"
            yield case, name, render_edit_prompt(instruction, case.source, text)


def _failure(code: str, *, unknown=False) -> ModelResult:
    return ModelResult(status="unknown" if unknown else "failed",
                       error=Error(code=code, message=ERRORS[code], retryable=False))


def _reply(payload: dict, key: str) -> ModelResult:
    if _tool_trace(payload):
        return _failure("tool_use_detected")
    if payload.get("model") != MODEL:
        return _failure("schema")
    choices = payload.get("choices", [])
    if len(choices) != 1 or choices[0].get("finish_reason") != "stop":
        return _failure("schema")
    msg = choices[0].get("message", {})
    answer = msg.get("content")
    if (msg.get("role") != "assistant" or msg.get("refusal")
            or not isinstance(answer, str) or not answer.strip() or len(answer) > 32_000
            or key in answer or TOKEN_LIKE.search(answer)):
        return _failure("schema")
    counts = payload.get("usage", {})
    completion = _count(counts, "completion_tokens")
    if completion is not None and completion > CAP:
        return _failure("schema")
    return ModelResult(output=answer, usage=Usage(
        model_id=MODEL, input_tokens=_count(counts, "prompt_tokens"), output_tokens=completion,
        # Announced free conditions are not a measured bill.
        cost_usd=None,
    ))


LIMIT_HEADERS = ("x-day-rate-limit", "x-minute-rate-limit")


def _reported_limits(headers: httpx.Headers) -> dict[str, int | None]:
    """Preserve only fixed names and bounded numbers, never raw headers."""
    limits = {}
    for name in LIMIT_HEADERS:
        value = headers.get(name, "")
        limits[name] = int(value) if re.fullmatch(r"[0-9]{1,12}", value) else None
    return limits


# Only fixed metadata labels are serialized. An unexpected field or finish
# reason can contain arbitrary provider data, so represent it with a marker.
_TOP_LABELS = frozenset("id object created model choices usage system_fingerprint service_tier error status output responses data metadata moderation".split())
_MESSAGE_LABELS = frozenset("role content reasoning_content reasoning thinking refusal tool_calls function_call annotations audio analysis final output_text reasoning_details chat_message".split())
_FINISH_LABELS = frozenset("stop length content_filter tool_calls function_call error end_turn max_tokens eos_token".split())


def _labels(obj, allow):
    if not isinstance(obj, dict):
        return []
    labels = set(obj)
    found = sorted(labels & allow)
    return found + (["<other>"] if labels - allow else [])


def _response_shape(payload):
    choices = payload.get("choices") if isinstance(payload, dict) else None
    choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
    message = choice.get("message")
    finish = choice.get("finish_reason")
    content = message.get("content") if isinstance(message, dict) else None
    blank = content is None or (isinstance(content, (str, list, dict)) and not
                                (content.strip() if isinstance(content, str) else content))
    return {"top_level_keys": _labels(payload, _TOP_LABELS),
            "message_keys": _labels(message, _MESSAGE_LABELS),
            "finish_reason": finish if isinstance(finish, str) and finish in _FINISH_LABELS
            else (None if finish is None else "<other>"),
            "content_empty": blank}


def _request(prompt: str, *, approved: bool, transport: httpx.BaseTransport | None = None,
             observed_limits: dict[str, int | None] | None = None,
             observed_shape: dict | None = None) -> ModelResult:
    """Called only by the six locked edits, never by a public app route."""
    start = monotonic()
    if not _localized():
        return _failure("local_only")
    if not approved or os.getenv("EXAONE_FREE_VERIFIED") != "1":
        return _failure("consent_required")
    key = os.getenv("EXAONE_API_KEY", "").strip()
    if not key:
        return _failure("missing_key")
    if key in prompt or not 1 < len(prompt) < 24_000:
        return _failure("schema")

    try:
        with httpx.Client(transport=transport, timeout=TIMEOUT, trust_env=False,
                          follow_redirects=False) as client:
            with client.stream("POST", ENDPOINT, headers={"Authorization": "Bearer " + key},
                               json={"model": MODEL, "reasoning_effort": EFFORT,
                                     "stream": False, "max_tokens": CAP,
                                     "messages": [{"role": "user", "content": prompt}]}) as r:
                if observed_limits is not None:
                    observed_limits.update(_reported_limits(r.headers))
                if r.status_code in (401, 403):
                    result = _failure("auth")
                elif r.status_code == 429:
                    result = _failure("rate_limit")
                elif r.status_code != 200:
                    result = _failure("provider_unavailable", unknown=r.status_code >= 500)
                else:
                    body = bytearray()
                    for chunk in r.iter_bytes(chunk_size=16384):
                        body.extend(chunk)
                        if len(body) > 1_000_000:
                            raise ValueError("oversize reply")
                    payload = json.loads(body)
                    if observed_shape is not None:
                        observed_shape.update(_response_shape(payload))
                    result = _reply(payload, key)
    except httpx.TimeoutException:
        result = _failure("timeout", unknown=True)
    except httpx.HTTPError:
        result = _failure("provider_unavailable", unknown=True)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        result = _failure("schema")
    result.duration_ms = int((monotonic() - start) * 1000)
    return result


def _persist(out, data: dict):
    out.seek(0)
    out.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    out.truncate()
    out.flush()
    os.fsync(out.fileno())


def _probe(inputs) -> int:
    prior = json.loads(_safe(RESULT).read_text(encoding="utf-8"))
    if (prior.get("attempted") != 2 or prior.get("status") != "stopped"
            or prior["rows"][0]["status"] != "success"
            or (prior["rows"][1]["case"], prior["rows"][1]["variant"],
                prior["rows"][1]["error"]["code"]) != ("d1", "plain-language", "schema")):
        raise ValueError("expected two recorded calls and a d1 MIT schema failure")
    case, name, prompt = next(row for row in inputs if (row[0].case_id, row[1]) == ("d1", "plain-language"))
    path = _safe("runs/private") / Path(PROBE).name
    report = {"model": MODEL, "reasoning_effort": EFFORT, "case": case.case_id, "variant": name,
              "prior_attempted": 2, "attempted": 1, "total_attempted": 3,
              "status": "pending", "start_utc": datetime.now(timezone.utc).isoformat(),
              "not_run": [[c.case_id, v] for c, v, _ in inputs if c.case_id != "d1"]}
    shape, limits = {}, dict.fromkeys(LIMIT_HEADERS)
    with path.open("x", encoding="utf-8", newline="\n") as out:
        _persist(out, report)  # Exclusive before transmitting; do not repeat after an interruption.
        result = _request(prompt, approved=True, observed_limits=limits, observed_shape=shape)
        report.update(status=result.status, response_shape=shape or None, reported_rate_limits=limits,
                      error_code=result.error.code if result.error else None,
                      end_utc=datetime.now(timezone.utc).isoformat())
        if result.status == "success":
            checks = run_checks(case, result.output)
            report.update(literal_checks_passed=sum(c.passed is True for c in checks), literal_checks=len(checks))
        _persist(out, report)
    print(MODEL, EFFORT, "d1-MIT probe", result.status, PROBE)
    return int(result.status != "success")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-owner-local", action="store_true")
    parser.add_argument("--probe-d1-mit", action="store_true")
    args = parser.parse_args(argv)
    inputs = list(_exercises())
    assert len(inputs) == ATTEMPTS
    info = {"model": MODEL, "reasoning_effort": EFFORT, "max_output_tokens": CAP,
            "dev_sha256": DEV_SHA, "skill_url": PIN, "skill_sha256": PIN_SHA,
            "maximum": ATTEMPTS, "judge": "literal-only",
            "pairs": [[c.case_id, name] for c, name, _ in inputs]}
    if not args.approved_owner_local:
        if args.probe_d1_mit:
            info.update(maximum=1, pairs=[["d1", "plain-language"]])
        print(json.dumps(dict(info, mode="preview", calls=0), ensure_ascii=False))
        return 0
    if not _localized() or os.getenv("EXAONE_FREE_VERIFIED") != "1":
        parser.error("local owner authorization and independently confirmed free use required")
    if not os.getenv("EXAONE_API_KEY", "").strip():
        parser.error("the owner's already-injected process key is missing")

    if args.probe_d1_mit:
        return _probe(inputs)

    folder = _safe("runs/private", make_dirs=True)
    p = folder / Path(RESULT).name
    if p.exists() or p.is_symlink():
        parser.error("comparison already attempted; review recorded rows without retrying")
    rows = []
    report = {**info, "status": "pending", "rows": rows,
              "start_utc": datetime.now(timezone.utc).isoformat(), "attempted": 0}
    with p.open("x", encoding="utf-8", newline="\n") as out:
        for case, name, prompt in inputs:
            item = {"case": case.case_id, "variant": name, "status": "pending",
                    "input_sha256": sha256(prompt.encode()).hexdigest()}
            rows.append(item)
            report["attempted"] = len(rows)
            _persist(out, report)
            limits, shape = dict.fromkeys(LIMIT_HEADERS), {}
            result = _request(prompt, approved=True, observed_limits=limits, observed_shape=shape)
            item.update(result.model_dump(mode="json"))
            item["reported_rate_limits"] = limits
            if result.status != "success":
                item["response_shape"] = shape or None
                report["status"] = "stopped"
                break
            checks = run_checks(case, result.output)
            item["checks"] = [c.model_dump() for c in checks]
            item["code_passed"] = all(c.passed is True for c in checks)
            item["semantic_passed"] = None
        else:
            report["status"] = "complete"
        for case, name, _ in inputs[report["attempted"]:]:
            rows.append({"case": case.case_id, "variant": name, "status": "not_run",
                         "reason": rows[report["attempted"] - 1]["error"]["code"]})
        report["end_utc"] = datetime.now(timezone.utc).isoformat()
        _persist(out, report)
    print(MODEL, EFFORT, report["status"], report["attempted"], RESULT)
    return int(report["status"] != "complete")


if __name__ == "__main__":
    raise SystemExit(main())
