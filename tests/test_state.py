"""No credentials, public lookups or paid providers. The DB files are test-only."""
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from engine.schemas import (CallSpec, Error, FlowError, Limits, ModelResult, Plan,
                            Reply, State, Usage)
from state.store import Store

OWNER = "case-owner"
TASK = CallSpec(key="edit:original:d1", tool="run_task", purpose="원문 편집")
OK = ModelResult(output="완료", usage=Usage(input_tokens=2, output_tokens=3, cost_usd=0))


@pytest.fixture
def url(tmp_path):
    return "sqlite:///" + (tmp_path / "state.db").as_posix()


@pytest.fixture
def store(url):
    s = Store(url)
    yield s
    s.close()


def prepared(s, plan=None):
    eid = s.create(OWNER, plan or Plan(goal="쉬운 설명")).experiment_id
    s.update(eid, OWNER, state=State.DISCOVERING)
    s.update(eid, OWNER, state=State.WAITING_APPROVAL)
    return eid


def active(s, **limits):
    eid = prepared(s, Plan(goal="쉬운 설명", limits=Limits(**limits)))
    s.approve(eid, OWNER)
    return eid


def fail(code, *, retry=True):
    return Reply(status="failed", error=Error(code=code, message="검증용 실패", retryable=retry))


def never():
    pytest.fail("unapproved or duplicate invocation")


def test_owner_approval_versions_and_terminal_report(store):
    plan = Plan(goal="수치 보존", limits=Limits(max_calls=10), candidate_urls=["A", "B"])
    eid = prepared(store, plan)
    with pytest.raises(FlowError) as exc:
        store.load(eid, "other-owner")
    assert exc.value.http_status == 404
    with pytest.raises(FlowError):
        store.approve(eid, "other-owner")
    with pytest.raises(FlowError) as exc:
        store.execute(eid, OWNER, CallSpec(key="find", tool="search_skills", purpose="탐색"), never)
    assert exc.value.code == "approval_required"
    with pytest.raises(FlowError):
        store.update(eid, OWNER, state=State.BENCHMARKING)
    with pytest.raises(FlowError):
        store.approve(eid, OWNER, Plan(goal=plan.goal))
    with pytest.raises(FlowError):
        store.approve(eid, OWNER, plan.model_copy(update={"limits": Limits(max_calls=11)}))
    narrower = Plan(goal=plan.goal, limits=Limits(max_calls=5), candidate_urls=["B"], improve=False)
    approved = store.approve(eid, OWNER, narrower)
    assert approved.approved and approved.plan == narrower
    with pytest.raises(FlowError):
        store.approve(eid, OWNER)
    with pytest.raises(FlowError):
        store.review(eid, OWNER, "수락")
    ver = approved.version
    store.update(eid, OWNER, expected_version=ver, patch={"a": 1})
    with pytest.raises(FlowError):
        store.update(eid, OWNER, expected_version=ver, patch={"a": 0})
    for state in [State.OPTIMIZING, State.VALIDATING, State.WAITING_REVIEW]:
        store.update(eid, OWNER, state=state)
    store.review(eid, OWNER, "거절")
    snap = store.update(eid, OWNER, patch={"report": "부분 보고서"})
    assert snap.state == State.COMPLETED and snap.decision == "거절"
    assert snap.data == {"a": 1, "report": "부분 보고서"}
    with pytest.raises(FlowError):
        store.execute(eid, OWNER, TASK, never)
    with pytest.raises(FlowError):
        store.update(eid, OWNER, state=State.BENCHMARKING)


def test_real_process_exit_recovers_once_and_never_repeats_unknown(store, url):
    eid = active(store)
    # Simulate loss of the Python process *inside* the second provider call.
    child = """
import os, sys
from engine.schemas import CallSpec, ModelResult
from state.store import Store
s = Store(sys.argv[1])
eid, owner = sys.argv[2:]
s.execute(eid, owner, CallSpec(key="one", tool="run_task", purpose="1"),
          lambda: ModelResult(output="saved"))
s.execute(eid, owner, CallSpec(key="two", tool="run_task", purpose="2"),
          lambda: os._exit(23))
"""
    death = subprocess.run([sys.executable, "-B", "-c", child, url, eid, OWNER],
                           capture_output=True, timeout=30)
    assert death.returncode == 23, death.stderr
    assert [c.status for c in store.load(eid, OWNER).trace] == ["success", "pending"]
    restarted = Store(url)
    try:
        assert restarted.recover() == 1
        assert restarted.recover() == 0
        snap = restarted.load(eid, OWNER)
        assert snap.state == State.PAUSED and snap.calls == snap.tasks == 2
        assert [c.status for c in snap.trace] == ["success", "unknown"]
        with pytest.raises(FlowError) as exc:
            restarted.resume(eid, OWNER)
        assert exc.value.code == "unknown"
        two = TASK.model_copy(update={"key": "two"})
        with pytest.raises(FlowError):
            restarted.execute(eid, OWNER, two, never)
        with pytest.raises(FlowError):
            restarted.update(eid, OWNER, patch={"reviewed_unknown": ["two"]})
        assert restarted.acknowledge_unknown(eid, OWNER, "two").state == State.PAUSED
        assert restarted.resume(eid, OWNER).state == State.BENCHMARKING
        one = TASK.model_copy(update={"key": "one"})
        assert restarted.execute(eid, OWNER, one, never)["output"] == "saved"
        assert restarted.execute(eid, OWNER, two, never)["status"] == "unknown"
        assert restarted.execute(eid, OWNER, TASK, lambda: OK)["status"] == "success"
        snap = restarted.load(eid, OWNER)
        assert snap.calls == snap.tasks == 3
        assert [c.key for c in snap.trace] == ["one", "two", TASK.key]
    finally:
        restarted.close()


def test_restart_between_calls_replays_before_budget_check(store, url):
    eid = active(store, max_calls=1)
    assert store.execute(eid, OWNER, TASK, lambda: OK) == OK.model_dump(mode="json")
    restarted = Store(url)
    try:
        assert restarted.recover() == 1
        restarted.resume(eid, OWNER)
        assert restarted.execute(eid, OWNER, TASK, never) == OK.model_dump(mode="json")
        assert restarted.load(eid, OWNER).calls == 1
    finally:
        restarted.close()


def test_concurrent_stores_cannot_start_second_call_or_resurrect_paused_run(store, url):
    eid = active(store)
    started, release = Event(), Event()
    other = Store(url)

    def provider():
        started.set()
        assert release.wait(10)
        return OK

    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            worker = pool.submit(store.execute, eid, OWNER, TASK, provider)
            try:
                assert started.wait(10)
                assert other.load(eid, OWNER).trace[0].status == "pending"
                for key in (TASK.key, "another"):
                    with pytest.raises(FlowError) as exc:
                        other.execute(eid, OWNER, TASK.model_copy(update={"key": key}), never)
                    assert exc.value.code == "busy"
                other.pause(eid, OWNER)
                with pytest.raises(FlowError):
                    other.resume(eid, OWNER)
            finally:
                release.set()
            with pytest.raises(FlowError) as exc:
                worker.result(timeout=10)
            assert exc.value.code == "paused"
        assert other.load(eid, OWNER).state == State.PAUSED
        other.resume(eid, OWNER)
        assert other.execute(eid, OWNER, TASK, never)["output"] == OK.output
        assert other.load(eid, OWNER).calls == 1
    finally:
        other.close()


@pytest.mark.parametrize("limits, change, before", [
    ({"max_tasks": 1}, {}, True),
    ({"max_calls": 1}, {"tool": "evaluate_result"}, True),
    ({"max_ms": 100}, {"max_ms": 101}, False),
    ({}, {"max_cost_usd": None}, False),
    ({}, {"max_cost_usd": 0.001}, False),
])
def test_budget_stops_before_unaffordable_call_and_allows_partial_report(store, limits, change, before):
    eid = active(store, **limits)
    if before:
        store.execute(eid, OWNER, TASK, lambda: OK)
    spec = TASK.model_copy(update={"key": "blocked", **change})
    with pytest.raises(FlowError) as exc:
        store.execute(eid, OWNER, spec, never)
    assert exc.value.code == "budget_exhausted"
    snap = store.update(eid, OWNER, patch={"partial": True})
    assert snap.state == State.BUDGET_EXHAUSTED and snap.data["partial"]
    assert snap.data["stop_reason"] == exc.value.message
    assert snap.calls == snap.tasks == len(snap.trace) == int(before)
    with pytest.raises(FlowError):
        store.resume(eid, OWNER)


def test_elapsed_includes_active_restart_but_not_approval_or_pause(store, monkeypatch):
    now = [1.0]
    monkeypatch.setattr("state.store.time", lambda: now[0])
    eid = prepared(store, Plan(goal="문서", limits=Limits(max_ms=1000)))
    now[0] += 1000
    assert store.approve(eid, OWNER).elapsed_ms == 0
    now[0] += 0.2
    assert store.pause(eid, OWNER).elapsed_ms == 200
    now[0] += 30
    assert store.resume(eid, OWNER).elapsed_ms == 200
    now[0] += 0.7
    assert store.recover() == 1
    assert store.resume(eid, OWNER).elapsed_ms == 900
    with pytest.raises(FlowError) as exc:
        store.execute(eid, OWNER, TASK.model_copy(update={"max_ms": 101}), never)
    assert exc.value.code == "budget_exhausted"


@pytest.mark.parametrize("code, retries", [("temporary", 2), ("schema", 1)])
def test_retries_are_checkpointed_and_bounded(store, code, retries):
    eid = active(store)
    result = store.execute(eid, OWNER, TASK, lambda: fail(code))
    assert result["status"] == "failed"
    assert store.execute(eid, OWNER, TASK, never) == result
    snap = store.load(eid, OWNER)
    assert snap.calls == snap.tasks == retries + 1
    assert [c.attempt for c in snap.trace] == list(range(1, retries + 2))


def test_each_retry_is_subject_to_limits(store):
    eid = active(store, max_calls=1)
    with pytest.raises(FlowError) as exc:
        store.execute(eid, OWNER, TASK, lambda: fail("temporary"))
    assert exc.value.code == "budget_exhausted"
    snap = store.load(eid, OWNER)
    assert snap.calls == 1 and snap.trace[0].status == "failed"


@pytest.mark.parametrize("code", ["auth", "isolation_unverified", "consent_required",
                                  "missing_key", "provider_unavailable", "free_unverified"])
def test_terminal_provider_failure_never_retries(store, code):
    eid = active(store)
    with pytest.raises(FlowError) as exc:
        store.execute(eid, OWNER, TASK, lambda: fail(code))
    assert exc.value.code == "auth"
    snap = store.load(eid, OWNER)
    assert snap.state == State.FAILED and snap.calls == 1
    assert snap.trace[0].error.code == code


def test_public_failure_falls_back_model_quota_requires_resume(store):
    eid = active(store)
    lookup = CallSpec(key="find", tool="search_skills", purpose="검색")
    assert store.execute(eid, OWNER, lookup, lambda: fail("rate_limit", retry=False))["status"] == "failed"
    assert store.load(eid, OWNER).state == State.BENCHMARKING
    with pytest.raises(FlowError) as exc:
        store.execute(eid, OWNER, TASK, lambda: fail("rate_limit"))
    assert exc.value.code == "quota"
    snap = store.load(eid, OWNER)
    assert snap.state == State.PAUSED and snap.calls == 2 and snap.tasks == 1
    store.resume(eid, OWNER)
    assert store.execute(eid, OWNER, TASK, lambda: OK)["output"] == OK.output
    assert store.load(eid, OWNER).trace[-1].attempt == 2


def test_trial_quotas_are_atomic_and_per_owner(store, monkeypatch):
    monkeypatch.setenv("TRIAL_GLOBAL_DAILY_LIMIT", "2")
    plan = Plan(goal="문서", provider="gemini", mode="trial", improve=False)
    snap = store.create(OWNER, plan, trial_limit=1)
    assert snap.plan.limits.max_tasks == 4 and snap.plan.limits.max_calls == 16
    with pytest.raises(FlowError) as exc:
        store.create(OWNER, plan, trial_limit=1)
    assert exc.value.http_status == 429
    store.create("second", plan, trial_limit=1)
    with pytest.raises(FlowError):
        store.create("third", plan, trial_limit=1)
    monkeypatch.setenv("TRIAL_GLOBAL_DAILY_LIMIT", "3")
    assert store.create("third", plan, trial_limit=1).state == State.CREATED


def test_unknown_provider_exception_is_not_retried_or_logged(store):
    eid = active(store)

    def disconnected():
        raise TimeoutError("do-not-log-exception-body")

    with pytest.raises(FlowError) as exc:
        store.execute(eid, OWNER, TASK, disconnected)
    assert exc.value.code == "unknown"
    snap = store.load(eid, OWNER)
    assert "do-not-log-exception-body" not in snap.model_dump_json()
    assert snap.trace[0].status == "unknown" and snap.calls == 1


def test_redaction_applies_before_persisting_and_replaying(store, monkeypatch):
    secret = "fake-key-not-for-storage"
    monkeypatch.setenv("GEMINI_API_KEY", secret)
    eid = active(store)
    spec = TASK.model_copy(update={"input_summary": "input: " + secret})
    result = store.execute(eid, OWNER, spec, lambda: ModelResult(output=secret))
    assert secret not in result["output"]
    assert store.execute(eid, OWNER, spec, never) == result
    assert secret not in store.load(eid, OWNER).model_dump_json()


@pytest.mark.parametrize("additional, reason", [(0, "작업 실행"), (62, "전체 호출")])
def test_hard_38_task_and_100_call_boundaries(additional, reason):
    """Exercise the actual defaults, not only reduced limits used in fast fixtures."""
    s = Store("sqlite://")
    try:
        eid = active(s)
        for i in range(38):
            task = TASK.model_copy(update={"key": f"edit:{i}"})
            s.execute(eid, OWNER, task, lambda: OK)
        for i in range(additional):
            judge = CallSpec(key=f"judge:{i}", tool="evaluate_result", purpose="평가")
            s.execute(eid, OWNER, judge, lambda: Reply())
        next_tool = "evaluate_result" if additional else "run_task"
        blocked = CallSpec(key="over", tool=next_tool, purpose="상한 확인")
        with pytest.raises(FlowError) as exc:
            s.execute(eid, OWNER, blocked, never)
        assert exc.value.code == "budget_exhausted" and reason in exc.value.message
        snap = s.load(eid, OWNER)
        assert snap.state == State.BUDGET_EXHAUSTED and snap.tasks == 38
        assert len(snap.trace) == snap.calls == (100 if additional else 38)
        assert all(c.status == "success" and c.attempt == 1 for c in snap.trace)
    finally:
        s.close()


def test_exact_twenty_minute_boundary_with_simulated_clock(store, monkeypatch):
    clock = [1_000_000]
    monkeypatch.setattr("state.store.time", lambda: clock[0] / 1000)
    eid = active(store)
    clock[0] += 1_199_999

    def last_millisecond():
        clock[0] += 1
        return Reply(duration_ms=1)

    assert store.execute(eid, OWNER, TASK, last_millisecond)["status"] == "success"
    with pytest.raises(FlowError) as exc:
        store.execute(eid, OWNER, TASK.model_copy(update={"key": "too-late"}), never)
    assert exc.value.code == "budget_exhausted"
    snap = store.load(eid, OWNER)
    assert snap.state == State.BUDGET_EXHAUSTED
    assert snap.elapsed_ms == 1_200_000 and snap.tasks == snap.calls == 1
