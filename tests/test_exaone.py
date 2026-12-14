from __future__ import annotations

import json

import httpx
import pytest
from pydantic import ValidationError

from engine.schemas import Plan
from experiments import exaone


@pytest.fixture
def configured(monkeypatch):
    for flag in ("RENDER", "RENDER_SERVICE_ID", "SKILL_FUSION_DEPLOYED", "EXAONE_API_KEY"):
        monkeypatch.delenv(flag, raising=False)
    monkeypatch.setenv("SKILL_FUSION_MODE", "local")
    monkeypatch.setenv("EXAONE_FREE_VERIFIED", "1")
    monkeypatch.setenv("EXAONE_API_KEY", "unit-test-fixture")
    return monkeypatch


def _response(**updates):
    return {"model": "k-exaone", "choices": [{
        "finish_reason": "stop", "message": {
            "role": "assistant", "content": "편집 완료", "reasoning_content": "do not capture this",
        }
    }], "usage": {"prompt_tokens": 42, "completion_tokens": 17}, **updates}


def _exercise():
    return list(exaone._exercises())[0][2]


def test_wire_request_and_return_only_approved_final(configured):
    seen = []
    def stub(req):
        seen.append(req)
        assert str(req.url) == exaone.ENDPOINT
        assert req.method == "POST" and req.headers["authorization"] == "Bearer unit-test-fixture"
        payload = json.loads(req.content)
        assert set(payload) == {"model", "reasoning_effort", "stream", "max_tokens", "messages"}
        assert payload["reasoning_effort"] == "low" and payload["stream"] is False
        assert len(payload["messages"]) == 1 and payload["messages"][0]["role"] == "user"
        assert "unit-test-fixture" not in payload["messages"][0]["content"]
        return httpx.Response(200, json=_response(), headers={
            "x-day-rate-limit": "120", "x-minute-rate-limit": "display-nothing",
            "x-unknown-secret": "mock-only",
        })
    caps = {}
    reply = exaone._request(_exercise(), approved=True, transport=httpx.MockTransport(stub),
                            observed_limits=caps)
    assert caps == {"x-day-rate-limit": 120, "x-minute-rate-limit": None}
    assert len(seen) == 1 and reply.status == "success"
    assert reply.usage.input_tokens == 42 and reply.usage.output_tokens == 17
    assert reply.usage.cost_usd is None and reply.usage.model_id == "k-exaone"
    assert reply.output == "편집 완료" and "reasoning" not in reply.model_dump_json()


@pytest.mark.parametrize("status,expected", [
    (401, "auth"), (403, "auth"), (429, "rate_limit"), (503, "provider_unavailable"),
    (302, "provider_unavailable"),
])
def test_non_success_is_not_replayed_or_redirected(configured, status, expected):
    calls = []
    def stub(req):
        calls.append(req)
        return httpx.Response(status, headers={"Location": "https://example.org/blocked"},
                              text="unit-test-fixture body must never be returned")
    reply = exaone._request(_exercise(), approved=True, transport=httpx.MockTransport(stub))
    assert len(calls) == 1 and reply.error.code == expected
    assert reply.error.retryable is False
    assert "unit-test-fixture" not in reply.model_dump_json()
    assert reply.output == ""
    assert reply.status == ("unknown" if status >= 500 else "failed")


def test_timeout_and_bad_reply_fail_closed(configured):
    def timed_out(req):
        raise httpx.ReadTimeout("do not log context", request=req)
    result = exaone._request(_exercise(), approved=True, transport=httpx.MockTransport(timed_out))
    assert result.status == "unknown" and result.error.code == "timeout"
    assert not result.error.retryable
    reason = {"role": "assistant", "content": "do not keep secret", "tool_calls": [{"id": 0}]}
    data = _response(choices=[{"finish_reason": "stop", "message": reason}])
    assert exaone._reply(data, "unit-test-fixture").error.code == "tool_use_detected"
    reason = {"role": "assistant", "content": "returned unit-test-fixture"}
    data = _response(choices=[{"finish_reason": "stop", "message": reason}])
    assert exaone._reply(data, "unit-test-fixture").error.code == "schema"
    assert exaone._reply(_response(usage={}), "unit-test-fixture").usage.output_tokens is None


@pytest.mark.parametrize("field,value,approved,code", [
    ("RENDER", "true", True, "local_only"),
    ("SKILL_FUSION_DEPLOYED", "1", True, "local_only"),
    ("SKILL_FUSION_MODE", "trial", True, "local_only"),
    ("EXAONE_FREE_VERIFIED", "0", True, "consent_required"),
    ("EXAONE_API_KEY", "", True, "missing_key"),
    ("EXAONE_FREE_VERIFIED", "1", False, "consent_required"),
])
def test_no_http_for_hosted_or_unapproved(configured, field, value, approved, code):
    configured.setenv(field, value)
    def never(_):
        pytest.fail("HTTP should not be used")
    reply = exaone._request(_exercise(), approved=approved, transport=httpx.MockTransport(never))
    assert reply.error.code == code


def test_preview_reports_six_frozen_edits_no_provider_no_standard_adapter(configured, capsys):
    def never(*a, **k):
        pytest.fail("preview must not use a provider")
    configured.setattr(exaone, "_request", never)
    assert exaone.main([]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["mode"] == "preview" and plan["calls"] == 0
    assert plan["maximum"] == 6 and len(plan["pairs"]) == 6
    assert {tuple(p) for p in plan["pairs"]} == {
        (case, variant) for case in ("d1", "d2", "d3") for variant in ("none", "plain-language")
    }
    with pytest.raises(ValidationError):
        Plan(goal="공개 어댑터가 아님을 확인하기", provider="exaone")

@pytest.mark.parametrize("fail_at,total", [(0, 6), (3, 3)])
def test_fixed_experiment_stops_safely_and_does_not_duplicate(configured, tmp_path, fail_at, total):
    pairs = list(exaone._exercises())
    configured.setattr(exaone, "ROOT", tmp_path)
    configured.setattr(exaone, "_exercises", lambda: iter(pairs))
    actual = exaone._request
    sent = []

    def mock(req):
        sent.append(req)
        if len(sent) == fail_at:
            return httpx.Response(429, text="untrusted body, never logged")
        return httpx.Response(200, json=_response())

    def intercepted(prompt, *, approved, observed_limits):
        return actual(prompt, approved=approved, transport=httpx.MockTransport(mock),
                      observed_limits=observed_limits)

    configured.setattr(exaone, "_request", intercepted)
    assert exaone.main(["--approved-owner-local"]) == bool(fail_at)
    report = json.loads((tmp_path / exaone.RESULT).read_bytes())
    assert len(sent) == report["attempted"] == total and len(report["rows"]) == 6
    assert report["status"] == ("stopped" if fail_at else "complete")
    if fail_at:
        assert report["rows"][fail_at - 1]["error"]["code"] == "rate_limit"
        assert all(row["status"] == "not_run" and row["reason"] == "rate_limit"
                   for row in report["rows"][fail_at:])
    assert all(row["semantic_passed"] is None for row in report["rows"] if row["status"] == "success")
    assert "do not capture" not in json.dumps(report) and "unit-test-fixture" not in json.dumps(report)
    with pytest.raises(SystemExit):
        exaone.main(["--approved-owner-local"])
    assert len(sent) == total
