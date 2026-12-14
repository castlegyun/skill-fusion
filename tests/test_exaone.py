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

    def intercepted(prompt, *, approved, observed_limits, observed_shape):
        return actual(prompt, approved=approved, transport=httpx.MockTransport(mock),
                      observed_limits=observed_limits, observed_shape=observed_shape)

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



def test_probe_shape_keeps_fixed_metadata_without_provider_text():
    from experiments.exaone import _response_shape
    payload = {"choices": [{"finish_reason": "length", "message": {
        "role": "assistant", "content": " ", "reasoning_content": "private reasoning",
        "PRIVATE_IN_KEY": "private value", "output_text": "private output"}}],
        "model": "private model id", "PRIVATE_TOP": "private body"}
    assert _response_shape(payload) == {
        "top_level_keys": ["choices", "model", "<other>"],
        "message_keys": ["content", "output_text", "reasoning_content", "role", "<other>"],
        "finish_reason": "length", "content_empty": True,
    }
    assert _response_shape({"choices": [{"finish_reason": "secret", "message": {"content": "text"}}]}) == {
        "top_level_keys": ["choices"], "message_keys": ["content"],
        "finish_reason": "<other>", "content_empty": False,
    }



def test_probe_sends_only_d1_mit_and_records_failure_shape(configured, tmp_path):
    pairs = list(exaone._exercises())
    configured.setattr(exaone, "ROOT", tmp_path)
    configured.setattr(exaone, "_exercises", lambda: iter(pairs))
    path = tmp_path / exaone.RESULT
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"attempted": 2, "status": "stopped", "rows": [
        {"status": "success"},
        {"case": "d1", "variant": "plain-language", "error": {"code": "schema"}},
    ]}), encoding="utf-8")
    sent = []
    actual = exaone._request

    def fake(request):
        sent.append(json.loads(request.content))
        payload = _response()
        row = payload["choices"][0]
        row["finish_reason"] = "length"
        row["message"]["content"] = ""
        row["message"]["reasoning_content"] = "DO_NOT_SAVE_PRIVATE_REASONING"
        return httpx.Response(200, json=payload)

    def intercepted(prompt, **kwargs):
        return actual(prompt, transport=httpx.MockTransport(fake), **kwargs)

    configured.setattr(exaone, "_request", intercepted)
    args = ["--approved-owner-local", "--probe-d1-mit"]
    assert exaone.main(args) == 1
    assert len(sent) == 1
    expected = next(prompt for case, name, prompt in pairs if (case.case_id, name) == ("d1", "plain-language"))
    assert sent[0]["messages"][0]["content"] == expected
    probe = (tmp_path / exaone.PROBE).read_text(encoding="utf-8")
    report = json.loads(probe)
    assert report["response_shape"]["finish_reason"] == "length"
    assert report["response_shape"]["content_empty"] is True
    assert report["total_attempted"] == 3 and len(report["not_run"]) == 4
    assert "DO_NOT_SAVE_PRIVATE_REASONING" not in probe
    assert report["error_code"] == "schema"
    with pytest.raises(FileExistsError):
        exaone.main(args)
    assert len(sent) == 1
