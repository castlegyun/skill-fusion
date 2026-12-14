"""One observed edit or judgment per checkpoint; no benchmark answer fed to an editor."""
from __future__ import annotations

from engine.providers import cli_cap

from collections.abc import Callable
from hashlib import sha256
from typing import Any

from checks.evaluation import evaluate_result
from engine.runner import run_task
from engine.schemas import (CallSpec, Case, EvaluateIn, Evaluation, FlowError, Invoke,
                            Reply, RunTaskIn, RunTaskOut, Snapshot)
from state.store import Store


def task_key(case: Case, variant_id: str) -> str:
    return f"{case.split}:{case.case_id}:{variant_id}"


def budget_timeout(s: Snapshot, maximum: float = 65) -> float:
    # Reserve the full time bound, leaving room for serializing the response.
    return max(1, min(maximum, (s.plan.limits.max_ms - s.elapsed_ms - 800)/1000))


def checkpoint(store: Store, s: Snapshot, owner: str, spec: CallSpec,
               fn: Callable[[], Reply], *,
               schema_repair: Callable[[], Reply] | None = None) -> dict[str, Any]:
    """Store reserves the attempt and enforces all limits before running fn."""
    return store.execute(s.experiment_id, owner, spec, fn, schema_repair=schema_repair)


def work_one(store: Store, s: Snapshot, owner: str, case: Case,
             variant: dict, invoke: Invoke, judge_mode: str = "original") -> Snapshot:
    """Run a single arm or judge it blindly on the next step. A crash between
    store.execute and update is safe: replay uses the exact committed reply.
    """
    rows = list(s.data.get("outputs", []))
    vid = variant["variant_id"]
    key = task_key(case, vid)
    row = next((r for r in rows if r["key"] == key), None)
    limit = budget_timeout(s)
    plan = s.plan
    instruction = f"{case.instruction}\n공통 편집 목표: {plan.goal}"
    if not row:
        req = RunTaskIn(
            case_id=case.case_id, variant_id=vid, provider=plan.provider, model_id=plan.model_id,
            source=case.source, instruction=instruction, skill_text=variant["content"],
            timeout_s=limit, approved=s.approved, max_output_tokens=cli_cap(plan.provider, 2048),
        )
        raw = checkpoint(store, s, owner, CallSpec(
            key="edit:" + key, tool="run_task", purpose="같은 편집 요청에서 지침의 효과 측정",
            input_summary=f"{case.case_id} · {variant['name']} · {len(case.source)}자",
            is_task=True, max_ms=round(limit*1000)), lambda: run_task(req, invoke=invoke))
        result = RunTaskOut.model_validate(raw)
        rows.append({
            "key": key, "run_id": result.run_id, "case_id": case.case_id, "variant_id": vid,
            "name": variant["name"], "split": case.split, "output": result.output,
            "task_status": result.status, "task_usage": result.usage.model_dump(),
            "task_cost_usd": result.usage.cost_usd, "task_duration_ms": result.duration_ms,
            "task_error": result.error.code if result.error else None,
            "task_diagnostic": result.claude_diagnostic.model_dump() if result.claude_diagnostic else None,
            "passed": None, "semantic_passed": None, "readability": None, "checks": [],
            "evidence": [result.error.message] if result.error else [],
            "judge_status": "pending" if result.status == "success" else "not_run",
        })
    elif row["judge_status"] == "pending":
        req = EvaluateIn(
            run_id=row["run_id"], case=case.model_copy(update={"instruction": instruction}),
            output=row["output"], provider=plan.provider, model_id=plan.model_id,
            timeout_s=limit, approved=s.approved,
        )
        def judge(repair=False):
            return evaluate_result(req, invoke=invoke, judge_mode=judge_mode, repair=repair)

        raw = checkpoint(store, s, owner, CallSpec(
            key="judge:" + key, tool="evaluate_result", purpose="후보명을 가린 채 보존 조건과 의미 검사",
            input_summary=f"{case.case_id} · 출력 {len(row['output'])}자", max_ms=round(limit*1000)),
            judge, schema_repair=(lambda: judge(repair=True)) if req.provider == "gemini" else None)
        grade = Evaluation.model_validate(raw)
        row.update({
            "judge_status": grade.status, "judge_usage": grade.usage.model_dump(),
            "judge_duration_ms": grade.duration_ms,
            "judge_error": grade.error.code if grade.error else None,
            "passed": grade.passed, "semantic_passed": grade.semantic_passed,
            "readability": grade.readability,
            "checks": [c.model_dump() for c in grade.checks],
            "criteria": grade.criteria, "notes": grade.notes,
            "evidence": grade.evidence + ([grade.error.message] if grade.error else []),
        })
    else:
        return s
    return store.update(s.experiment_id, owner, patch={"outputs": rows})


def next_pair(s: Snapshot, cases: list[Case], variants: list[dict]):
    complete = {r["key"] for r in s.data.get("outputs", []) if r["judge_status"] != "pending"}
    # Alternate which condition goes first per case to avoid a fixed order advantage.
    for i, case in enumerate(cases):
        order = variants[i % len(variants):] + variants[:i % len(variants)]
        for variant in order:
            if task_key(case, variant["variant_id"]) not in complete:
                return case, variant
    return None


def case_meta(cases: list[Case]) -> list[dict]:
    return [{"case_id": c.case_id, "split": c.split, "provenance": c.provenance,
             "input_sha256": sha256(c.model_dump_json().encode()).hexdigest()} for c in cases]
