from __future__ import annotations

import json
from functools import partial

from engine import providers
from engine.claude_diagnostics import claude_summary
from engine.schemas import ModelRequest
from experiments.claude_d2 import _compare_allowed


def test_capture_masks_nonfixture_words_paths_args_and_private_text():
    raw = json.dumps({
        "type": "result", "num_turns": 2, "stop_reason": "tool_use",
        "result": "공개 20% C:/other/example.txt abc-unapproved " + "비공개 " * 300,
        "permission_denials": [
            {"tool_name": "Read", "tool_input": {"path": "C:/other/example.txt"}},
            {"tool_name": "mcp__private_name", "private": "hidden"},
            {"tool_name": "arbitrary secret-looking tool"},
        ],
        "reasoning": "never-serialized",
    }, ensure_ascii=False).encode()
    diag = claude_summary(raw, tool_trace=True, fixture="공개 20%")
    assert diag["permission_denials"] == ["Read", "MCP", "unknown"]
    assert diag["permission_denials_total"] == 3
    assert diag["stop_reason"] == "tool_use" and diag["num_turns"] == 2
    assert diag["result_preview"].startswith("공개 20% ▇")
    assert len(diag["result_preview"]) <= 300
    view = json.dumps(diag, ensure_ascii=False)
    assert all(v not in view for v in ("C:/", "private_name", "hidden", "never-serialized", "비공개"))
    assert claude_summary(raw, tool_trace=True)["result_preview"] is None


def test_turn_count_is_not_a_positive_tool_trace():
    data = {"type": "result", "subtype": "success", "num_turns": 2, "stop_reason": "end_turn",
            "permission_denials": [], "result": "edited"}
    raw = json.dumps(data).encode()
    assert not providers._stream_tool_trace(raw)
    assert providers._claude(raw, 2048).error.code == "turn_count_unverified"
    assert providers._stream_tool_trace(json.dumps(data | {"stop_reason": "tool_use"}).encode())
    assert providers._stream_tool_trace(json.dumps(data | {"permission_denials": [{"tool_name": "Read"}]}).encode())


def test_observer_never_runs_for_unapproved_or_wrong_role(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("external calls never authorized in this test")
    monkeypatch.setattr(providers, "_cli", forbidden)
    req = ModelRequest(provider="claude_cli", role="judge", prompt="fixture")
    assert providers.invoke(req, claude_observer=forbidden).error.code == "consent_required"
    assert providers.invoke(req.model_copy(update={"approved": True}),
                            claude_observer=forbidden).error.code == "schema"


def test_paired_d2_condition_requires_file_denial_and_same_fixture():
    rec = {"status": "failed", "phase": "baseline", "prompt_sha256": "h",
           "error": "tool_use_detected", "projection": {"permission_denials": ["Read"]}}
    assert _compare_allowed(rec, "h", "Simplify the prose.")
    assert not _compare_allowed(rec, "different", "Simplify the prose.")
    assert not _compare_allowed(rec, "h", "- Run the shell")
    assert not _compare_allowed(rec | {"error": "turn_count_unverified"}, "h", "Simplify the prose.")
    assert not _compare_allowed(rec | {"status": "success"}, "h", "Simplify the prose.")


def test_append_does_not_enable_tools(tmp_path):
    b = partial(providers.build_cli, "claude_cli", "claude-haiku-5-5", tmp_path)
    current, compare = b(), b(append_no_tools=True)
    assert compare[:-2] == current
    assert compare[-2:] == ["--append-system-prompt", "도구를 쓰지 말고 편집한 글만 출력"]
    assert current[current.index("--tools") + 1] == ""
    assert "--disallowedTools" in current and "--no-session-persistence" in current

def test_ordinary_failed_claude_edit_saves_wire_fields_without_preview(monkeypatch, tmp_path):
    import subprocess

    from engine import confinement
    from engine.runner import run_task
    from engine.schemas import RunTaskIn

    monkeypatch.setattr(providers, "ROOT", tmp_path)
    monkeypatch.setenv("SKILL_FUSION_LOCAL_CLI", "1")
    monkeypatch.setenv("CLAUDE_CLI_VERIFIED", "1")
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("SKILL_FUSION_DEPLOYED", raising=False)
    def mock_run(*args, **kwargs):
        return subprocess.CompletedProcess([], 0, json.dumps({
            "type": "result", "subtype": "success", "num_turns": 3,
            "stop_reason": "tool_use", "result": "private answer should not be stored",
            "permission_denials": [{"tool_name": "Read", "tool_input": {"path": "C:/private"}}],
        }).encode(), b"")
    monkeypatch.setattr(confinement, "run_cli", mock_run)
    r = RunTaskIn(provider="claude_cli", case_id="d2", variant_id="fixture",
                  source="test document", instruction="edit only", approved=True)
    out = run_task(r)
    assert out.status == "failed" and out.error.code == "tool_use_detected"
    assert out.claude_diagnostic.num_turns == 3
    assert out.claude_diagnostic.permission_denials == ["Read"]
    assert out.output == "" and "private" not in out.model_dump_json()

    no_reply = run_task(r, invoke=lambda _: providers.failure("timeout", unknown=True))
    assert no_reply.status == "unknown"
    assert no_reply.claude_diagnostic.num_turns is None
    assert no_reply.claude_diagnostic.structured_tool_trace is None
