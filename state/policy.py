"""Rules for the v1.1 state machine. Changes of authority have dedicated methods."""
from __future__ import annotations

from engine.schemas import Call, CallSpec, FlowError, Plan, State

ACTIVE = {State.BENCHMARKING, State.OPTIMIZING, State.VALIDATING}
RUNNING = ACTIVE | {State.DISCOVERING}
TERMINAL = {State.COMPLETED, State.CANCELLED, State.FAILED, State.BUDGET_EXHAUSTED}
NEXT = {
    State.CREATED: {State.DISCOVERING},
    State.DISCOVERING: {State.WAITING_APPROVAL},
    State.BENCHMARKING: {State.OPTIMIZING, State.VALIDATING, State.WAITING_REVIEW},
    State.OPTIMIZING: {State.VALIDATING, State.WAITING_REVIEW},
    State.VALIDATING: {State.WAITING_REVIEW},
}

PUBLIC = {"search_skills", "fetch_skill"}
FATAL = {"auth", "isolation_unverified", "consent_required", "missing_key",
         "provider_unavailable", "free_unverified"}
QUOTA = {"rate_limit", "quota"}
SCHEMA = {"schema", "schema_error"}


def require(condition: bool, message: str = "현재 단계에서 수행할 수 없습니다.") -> None:
    if not condition:
        raise FlowError("conflict", message)


def same_scope(old: Plan, new: Plan) -> bool:
    """Never silently switch from explicitly supplied URLs to open search."""
    old_limits = old.limits.model_dump()
    return (
        new.model_dump(exclude={"limits", "candidate_urls", "improve"})
        == old.model_dump(exclude={"limits", "candidate_urls", "improve"})
        and all(n <= old_limits[k] for k, n in new.limits.model_dump().items())
        and (not new.improve or old.improve)
        and set(new.candidate_urls) <= set(old.candidate_urls)
        and bool(new.candidate_urls) == bool(old.candidate_urls)
        and len(new.candidate_urls) <= len(old.candidate_urls)
    )


def budget_reason(plan: Plan, spec: CallSpec, *, tasks: int, calls: int,
                  spent: float, elapsed: int) -> str | None:
    limits = plan.limits
    if calls >= limits.max_calls:
        return f"전체 호출 상한({limits.max_calls}회)에 도달했습니다."
    if (spec.is_task or spec.tool == "run_task") and tasks >= limits.max_tasks:
        return f"작업 실행 상한({limits.max_tasks}회)에 도달했습니다."
    if elapsed + spec.max_ms > limits.max_ms:
        return "남은 실행 시간으로 다음 호출을 마칠 수 없습니다."
    if spec.max_cost_usd is None:
        return "다음 호출의 최대 비용을 확인할 수 없습니다."
    if spent + spec.max_cost_usd > limits.max_cost_usd:
        return "다음 호출을 포함하면 승인된 비용 상한을 초과합니다."
    return None


def can_retry(history: list[Call]) -> bool:
    """A schema correction gets at most one retry, and no key gets >3 attempts."""
    last = history[-1]
    if last.status != "failed" or len(history) >= 3:
        return False
    error = last.result["error"]
    if error["code"] in SCHEMA:
        return sum(c.result["error"]["code"] in SCHEMA for c in history) == 1
    if last.tool not in PUBLIC:
        if error["code"] in FATAL:
            return False
        if error["code"] in QUOTA:
            return True  # A human must first resume the paused experiment.
    return error["retryable"]


def summary(result: dict) -> str:
    """Do not duplicate raw text, model reasoning, or credentials in the trace."""
    if result["error"]:
        return result["error"]["code"][:120]
    if "candidates" in result:
        return f'후보 {len(result["candidates"])}개'
    if "license_status" in result:
        return f'라이선스: {result["license_status"]}'
    if "output" in result:
        return f'출력 {len(result["output"])}자'
    if "passed" in result:
        return {True: "통과", False: "미통과", None: "미판정"}[result["passed"]]
    if "artifact_ids" in result:
        return f'내보낸 파일 {len(result["artifact_ids"])}개'
    if "variant_id" in result:
        return "후보 버전 저장"
    return "완료"
