"""Synchronous, restartable checkpoints for the Skill Fusion service.

Use one app worker and call recover() once before accepting requests. Never hold
a DB transaction while invoking an external tool. A committed pending row is an
at-most-once reservation: after a crash it is *not* evidence of non-execution.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import RLock
from time import time
from typing import Callable

from pydantic import ValidationError
from sqlalchemy import create_engine, make_url, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from engine.schemas import (Base, Call, CallSpec, Error, Experiment, FlowError, Plan,
                            Reply, Snapshot, State, Trace, TrialQuota)
from .policy import (ACTIVE, FATAL, NEXT, PUBLIC, QUOTA, RUNNING, TERMINAL,
                     SCHEMA, budget_reason, can_retry, require, same_scope, summary)

UNKNOWN = "호출 결과를 확인할 수 없습니다. 재호출하지 않고 사용자 확인을 기다립니다."
REVIEWED = "reviewed_unknown"


def _clean(value):
    """Last line of defense if a provider echoes a configured secret."""
    secrets = [s for k in ("GEMINI_API_KEY", "GITHUB_TOKEN") if (s := os.getenv(k))]
    if not secrets:
        return value

    def redact(v):
        if isinstance(v, str):
            for secret in secrets:
                v = v.replace(secret, "[redacted]")
        elif isinstance(v, dict):
            return {redact(k): redact(item) for k, item in v.items()}
        elif isinstance(v, list):
            return [redact(item) for item in v]
        return v

    return redact(value)


def _plan(value: Plan) -> Plan:
    plan = Plan.model_validate(_clean(value.model_dump(mode="json")))
    if plan.mode == "trial":
        plan.limits.max_tasks = min(plan.limits.max_tasks, 4)
        plan.limits.max_calls = min(plan.limits.max_calls, 16)
    return plan


def _elapsed(exp: Experiment, now: float) -> int:
    if exp.active_since is None:
        return exp.elapsed_ms
    delta = max(0, round((now - exp.active_since) * 1000))
    return min(2_147_483_647, exp.elapsed_ms + delta)


def _move(exp: Experiment, state: State, now: float, reason: str | None = None):
    if state == State.PAUSED and exp.state != State.PAUSED:
        exp.paused_from = exp.state
    elif state != State.PAUSED:
        exp.paused_from = None
    exp.elapsed_ms = _elapsed(exp, now)
    exp.active_since = now if state in RUNNING else None
    exp.state = state.value
    if reason:
        exp.data = {**exp.data, "stop_reason": reason}


def _trace(c: Call) -> Trace:
    result = c.result or {}
    return Trace(key=c.key, tool=c.tool, purpose=c.purpose, input_summary=c.input_summary,
                 output_summary=c.output_summary, status=c.status, attempt=c.attempt,
                 error=result.get("error"), usage=result.get("usage", {}),
                 duration_ms=c.duration_ms, started_at=c.started_at, finished_at=c.finished_at)


def _snapshot(db: Session, exp: Experiment) -> Snapshot:
    calls = db.scalars(select(Call).where(Call.experiment_id == exp.id).order_by(Call.id))
    return Snapshot(experiment_id=exp.id, state=exp.state, plan=exp.plan,
                    approved=exp.approved, decision=exp.decision, data=exp.data,
                    tasks=exp.tasks, calls=exp.calls, spent_usd=exp.spent_usd,
                    elapsed_ms=_elapsed(exp, time()), trace=[_trace(c) for c in calls],
                    version=exp.version)


def _pending(db: Session, exp: Experiment) -> Call | None:
    return db.scalar(select(Call).where(Call.experiment_id == exp.id, Call.status == "pending"))


def _unknown() -> dict:
    return Reply(status="unknown", error=Error(code="unknown", message=UNKNOWN)).model_dump(mode="json")


def _complete(call: Call, result: dict, now: float):
    call.result, call.status = result, result["status"]
    call.finished_at = now
    wall_ms = round((now - call.started_at) * 1000)
    call.duration_ms = min(2_147_483_647, max(result["duration_ms"], wall_ms))
    call.output_summary = summary(result)


class Store:
    def __init__(self, database_url: str):
        url = make_url(database_url)
        if url.drivername in {"postgres", "postgresql"}:
            url = url.set(drivername="postgresql+psycopg")
        self.sqlite = url.get_backend_name() == "sqlite"
        options = {}
        if self.sqlite and url.database in (None, "", ":memory:"):
            options = {"poolclass": StaticPool, "connect_args": {"check_same_thread": False}}
        self.engine = create_engine(url, pool_pre_ping=True, hide_parameters=True, **options)
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        self._lock = RLock()  # StaticPool shares one connection across test threads.

    def close(self):
        self.engine.dispose()

    @contextmanager
    def _db(self, *, write: bool = True):
        with self._lock, self.sessions.begin() as db:
            if self.sqlite:
                # SQLite has no SELECT FOR UPDATE. Reserve its writer before reading.
                db.connection().exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    @staticmethod
    def _get(db: Session, experiment_id: str, owner: str) -> Experiment:
        stmt = select(Experiment).where(Experiment.id == experiment_id, Experiment.owner == owner)
        exp = db.scalar(stmt.with_for_update())
        if exp is None:
            raise FlowError("not_found", "실험을 찾을 수 없습니다.", 404)
        return exp

    def _consume(self, db: Session, owner: str, limit: int):
        insert = sqlite_insert if self.sqlite else pg_insert
        db.execute(insert(TrialQuota).values(owner=owner, count=0).on_conflict_do_nothing())
        result = db.execute(update(TrialQuota).where(
            TrialQuota.owner == owner, TrialQuota.count < limit
        ).values(count=TrialQuota.count + 1))
        if result.rowcount != 1:
            raise FlowError("trial_quota", "무료 체험 횟수를 모두 사용했습니다.", 429)

    def create(self, owner: str, plan: Plan, *, trial_limit: int = 3) -> Snapshot:
        require(bool(owner.strip()) and len(owner) <= 128 and not owner.startswith("!global:"),
                "사용자 식별자를 확인하세요.")
        plan = _plan(plan)
        with self._db() as db:
            if plan.mode == "trial":
                self._consume(db, owner, trial_limit)
                day = datetime.now(timezone.utc).date().isoformat()
                self._consume(db, "!global:" + day, int(os.getenv("TRIAL_GLOBAL_DAILY_LIMIT", "20")))
            exp = Experiment(owner=owner, plan=plan.model_dump(mode="json"))
            db.add(exp)
            db.flush()
            return _snapshot(db, exp)

    def load(self, experiment_id: str, owner: str) -> Snapshot:
        with self._db(write=False) as db:
            return _snapshot(db, self._get(db, experiment_id, owner))

    def update(self, experiment_id: str, owner: str, *, state: State | None = None,
               patch: dict | None = None, expected_version: int | None = None) -> Snapshot:
        with self._db() as db:
            exp = self._get(db, experiment_id, owner)
            require(expected_version is None or exp.version == expected_version,
                    "다른 요청이 먼저 변경했습니다. 최신 상태를 다시 불러오세요.")
            if state is not None and state != exp.state:
                state = State(state)
                require(exp.state not in TERMINAL)
                if state == State.PAUSED:
                    require(exp.state in RUNNING)
                elif state not in {State.CANCELLED, State.FAILED, State.BUDGET_EXHAUSTED}:
                    require(state in NEXT.get(exp.state, set()))
                    require(not _pending(db, exp), "진행 중인 호출이 있습니다.")
                now = time()
                _move(exp, state, now)
                if state == State.PAUSED and _pending(db, exp):
                    exp.active_since = now  # Still charge in-flight time until the reply.
            if patch:
                require(REVIEWED not in patch or patch[REVIEWED] == exp.data.get(REVIEWED))
                exp.data = {**exp.data, **_clean(patch)}
            exp.version += 1
            return _snapshot(db, exp)

    def approve(self, experiment_id: str, owner: str, plan: Plan | None = None) -> Snapshot:
        with self._db() as db:
            exp = self._get(db, experiment_id, owner)
            require(exp.state == State.WAITING_APPROVAL and not exp.approved)
            if plan is not None:
                new = _plan(plan)
                require(same_scope(Plan.model_validate(exp.plan), new),
                        "기존 계획의 범위를 늘리거나 변경하려면 새 실험을 만드세요.")
                exp.plan = new.model_dump(mode="json")
            exp.approved = True
            _move(exp, State.BENCHMARKING, time())
            exp.version += 1
            return _snapshot(db, exp)

    def pause(self, experiment_id: str, owner: str) -> Snapshot:
        return self.update(experiment_id, owner, state=State.PAUSED)

    @staticmethod
    def _unresolved(db: Session, exp: Experiment) -> set[str]:
        unknown = db.scalars(select(Call.key).where(
            Call.experiment_id == exp.id, Call.status == "unknown"))
        return set(unknown) - set(exp.data.get(REVIEWED, []))

    def acknowledge_unknown(self, experiment_id: str, owner: str, key: str) -> Snapshot:
        """Acknowledge and skip; never convert an uncertain result into a success."""
        with self._db() as db:
            exp = self._get(db, experiment_id, owner)
            require(exp.state == State.PAUSED and key in self._unresolved(db, exp))
            exp.data = {**exp.data, REVIEWED: [*exp.data.get(REVIEWED, []), key],
                        "stop_reason": "미확인 호출을 재실행하지 않고 건너뛰도록 확인했습니다."}
            exp.version += 1
            return _snapshot(db, exp)

    def resume(self, experiment_id: str, owner: str) -> Snapshot:
        with self._db() as db:
            exp = self._get(db, experiment_id, owner)
            require(exp.state == State.PAUSED and exp.paused_from in RUNNING)
            require(not _pending(db, exp), "진행 중인 호출이 있습니다.")
            if self._unresolved(db, exp):
                raise FlowError("unknown", UNKNOWN)
            _move(exp, State(exp.paused_from), time())
            exp.data = {k: v for k, v in exp.data.items() if k != "stop_reason"}
            exp.version += 1
            return _snapshot(db, exp)

    def review(self, experiment_id: str, owner: str, decision: str) -> Snapshot:
        with self._db() as db:
            exp = self._get(db, experiment_id, owner)
            require(exp.state == State.WAITING_REVIEW and exp.approved)
            require(0 < len(decision.strip()) <= 180, "결정을 입력하세요.")
            exp.decision = _clean(decision.strip())
            _move(exp, State.COMPLETED, time())
            exp.version += 1
            return _snapshot(db, exp)

    def recover(self) -> int:
        """Boot only. Do not steal live reservations from other workers."""
        now = time()
        with self._db() as db:
            pending = select(Call.experiment_id).where(Call.status == "pending")
            rows = db.scalars(select(Experiment).where(
                Experiment.active_since.is_not(None) | Experiment.id.in_(pending)
            ).with_for_update()).all()
            for exp in rows:
                call = _pending(db, exp)
                if call:
                    _complete(call, _unknown(), now)
                if exp.state not in TERMINAL:
                    reason = UNKNOWN if call else "실행이 중단되었습니다. 저장된 단계부터 재개할 수 있습니다."
                    _move(exp, State.PAUSED, now, reason)
                exp.version += 1
            return len(rows)

    def _reserve(self, experiment_id: str, owner: str, spec: CallSpec, *,
                 single_schema_repair=False) -> tuple[int, bool] | dict | FlowError:
        """Return a committed attempt id and repair flag, a replay, or a committed stop."""
        with self._db() as db:
            exp = self._get(db, experiment_id, owner)
            if not exp.approved:
                raise FlowError("approval_required", "외부 호출 전에 실험 계획을 승인하세요.")
            history = db.scalars(select(Call).where(
                Call.experiment_id == exp.id, Call.key == spec.key
            ).order_by(Call.attempt)).all()
            repair = False
            if history:
                last = history[-1]
                prior_schema = [call for call in history if call.status == "failed"
                                and call.result["error"]["code"] in SCHEMA]
                repair = bool(single_schema_repair and prior_schema)
                require(last.tool == spec.tool, "동일한 호출 키를 다른 도구에 사용할 수 없습니다.")
                if last.status == "unknown" and spec.key not in exp.data.get(REVIEWED, []):
                    raise FlowError("unknown", UNKNOWN)
                if last.status != "pending" and (
                    not can_retry(history) or (repair and prior_schema[-1].id != last.id)
                ):
                    return last.result
            if _pending(db, exp):
                raise FlowError("busy", "진행 중인 호출이 있습니다.")
            require(exp.state in ACTIVE)
            now = time()
            plan = Plan.model_validate(exp.plan)
            reason = budget_reason(plan, spec, tasks=exp.tasks, calls=exp.calls,
                                   spent=exp.spent_usd, elapsed=_elapsed(exp, now))
            exp.version += 1
            if reason:
                _move(exp, State.BUDGET_EXHAUSTED, now, reason)
                return FlowError("budget_exhausted", reason)
            is_task = spec.is_task or spec.tool == "run_task"
            call = Call(experiment_id=exp.id, key=spec.key, tool=spec.tool, is_task=is_task,
                        purpose=spec.purpose[:1000], input_summary=spec.input_summary[:1500],
                        max_cost_usd=spec.max_cost_usd, attempt=len(history) + 1, started_at=now)
            exp.tasks += int(is_task)
            exp.calls += 1
            db.add(call)
            db.flush()
            return call.id, repair

    def _finish(self, experiment_id: str, owner: str, call_id: int, result: dict) -> FlowError | None:
        with self._db() as db:
            exp = self._get(db, experiment_id, owner)
            call = db.get(Call, call_id)
            require(call.status == "pending" and call.experiment_id == experiment_id)
            now = time()
            _complete(call, result, now)
            # Account for provider-reported duration even if the wall clock moved.
            wall = max(0, round((now - call.started_at) * 1000))
            extra = max(0, call.duration_ms - wall)
            exp.elapsed_ms = min(2_147_483_647, _elapsed(exp, now) + extra)
            exp.active_since = now if exp.state in RUNNING else None
            cost = result["usage"]["cost_usd"]
            if cost is not None:
                exp.spent_usd += cost
            exp.version += 1
            if exp.state in TERMINAL:
                return FlowError("stopped", "실험이 이미 종료되었습니다.")
            if call.status == "unknown":
                _move(exp, State.PAUSED, now, UNKNOWN)
                return FlowError("unknown", UNKNOWN)
            limits = Plan.model_validate(exp.plan).limits
            if exp.elapsed_ms > limits.max_ms or exp.spent_usd > limits.max_cost_usd:
                reason = "실제 실행 시간 또는 비용이 승인 한도를 초과했습니다."
                _move(exp, State.BUDGET_EXHAUSTED, now, reason)
                return FlowError("budget_exhausted", reason)
            if call.status == "failed" and call.tool not in PUBLIC:
                error = result["error"]
                if error["code"] in FATAL:
                    _move(exp, State.FAILED, now, error["message"])
                    return FlowError("auth", error["message"])
                if error["code"] in QUOTA:
                    _move(exp, State.PAUSED, now, error["message"])
                    return FlowError("quota", error["message"], 429)
            if exp.state == State.PAUSED:
                return FlowError("paused", "현재 호출을 저장하고 일시중단했습니다.")
            return None

    def execute(self, experiment_id: str, owner: str, spec: CallSpec,
                fn: Callable[[], Reply], *, schema_repair: Callable[[], Reply] | None = None) -> dict:
        spec = CallSpec.model_validate(_clean(spec.model_dump(mode="json")))
        while True:
            reserved = self._reserve(experiment_id, owner, spec, single_schema_repair=schema_repair is not None)
            if isinstance(reserved, FlowError):
                raise reserved
            if isinstance(reserved, dict):
                return reserved
            call_id, repair = reserved
            try:
                reply = schema_repair() if repair and schema_repair is not None else fn()
                if not isinstance(reply, Reply):
                    raise TypeError("Invalid tool result")
                result = _clean(reply.model_dump(mode="json"))
            except ValidationError:
                result = Reply(status="failed", error=Error(
                    code="schema", message="응답 형식이 스키마와 다릅니다.")).model_dump(mode="json")
            except Exception:
                # No proof of non-execution. Do not log raw exceptions or retry.
                result = _unknown()
            stop = self._finish(experiment_id, owner, call_id, result)
            if stop:
                raise stop
            if result["status"] != "failed":
                return result
            # Re-enter the transaction for each retry. _reserve checks history
            # and budgets, and returns the final failure once retries are spent.
