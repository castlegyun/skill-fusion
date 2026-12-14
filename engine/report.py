"""Candidate selection and export. All artifacts are built from the owning DB row."""
from __future__ import annotations

from hashlib import sha256
from html import escape
import io
import json
from urllib.parse import quote
from zipfile import ZipFile, ZIP_DEFLATED

from .schemas import ExportIn, ExportOut, SaveVariantIn, SaveVariantOut, Snapshot, State

BASELINE = "none"
HOLD = "hold"


def save_variant(req: SaveVariantIn) -> SaveVariantOut:
    """Content-addressed revision. Store.execute commits this result before reuse."""
    digest = sha256(req.content.encode()).hexdigest()
    return SaveVariantOut(variant_id="v-" + digest[:16], hash=digest)


def costs(rows: list[dict], field: str) -> float | None:
    values = [r.get(field) for r in rows]
    if not values or any(x is None for x in values):
        return None
    return sum(values)


def ranking(rows: list[dict], variants: list[dict], expected: int) -> list[dict]:
    result = []
    for v in variants:
        subset = [r for r in rows if r["variant_id"] == v["variant_id"]]
        known = [r for r in subset if r.get("passed") is not None]
        grades = [r["readability"] for r in known if r.get("readability") is not None]
        passed = sum(r["passed"] is True for r in known)
        result.append({
            "variant_id": v["variant_id"], "name": v["name"],
            "passed": passed, "total": expected, "unknown": max(0, expected-len(known)),
            "failed": len(known)-passed,
            "completed": sum(r.get("task_status") == "success" for r in subset),
            "mean_readability": round(sum(grades)/len(grades), 2) if grades else None,
            "task_cost_usd": costs(subset, "task_cost_usd"),
            "length": len(v.get("content", "")),
        })
    return sorted(result, key=lambda r: (-r["passed"], r["unknown"],
                                         -(r["mean_readability"] or 0), r["length"]))


def decide(rows: list[dict], variants: list[dict], expected: int) -> tuple[list, str, str]:
    scores = ranking(rows, variants, expected)
    if len(scores) < 2 or expected < 1 or any(r["unknown"] for r in scores):
        return scores, HOLD, "후보 또는 검증된 판정이 부족해 추천을 보류합니다."
    if scores[0]["passed"] == 0:
        return scores, HOLD, "필수 조건을 통과한 결과가 없습니다."
    kind = {v["variant_id"]: v["kind"] for v in variants}
    # A new failure against the best existing method cannot be hidden by the mean.
    original = next(r for r in scores if kind[r["variant_id"]] != "improved")
    passed_before = {r["case_id"] for r in rows
                     if r["variant_id"] == original["variant_id"] and r.get("passed") is True}
    omitted = set()
    for r in scores:
        vid = r["variant_id"]
        if kind[vid] != "improved":
            continue
        after = {x["case_id"] for x in rows if x["variant_id"] == vid and x.get("passed") is True}
        if passed_before - after:
            omitted.add(vid)
    best = next(r for r in scores if r["variant_id"] not in omitted)
    text = (f'{best["name"]}: 필수 조건 {best["passed"]}/{expected}건 통과. '
            "같은 통과 수에서는 가독성, 이어서 짧은 지침을 우선했습니다.")
    if omitted:
        text += " 기존에 통과한 문제를 놓친 개선안은 채택하지 않았습니다."
    if best["variant_id"] == BASELINE:
        text += " 별도 스킬이 필요하다는 근거가 부족합니다."
    return scores, best["variant_id"], text + " 이 표본에 한정한 잠정 추천입니다."


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _cell(text) -> str:
    return escape(str(text)).replace("|", "&#124;").replace("\n", " ").replace("\r", " ")


def _selected(s: Snapshot) -> dict | None:
    winner = s.data.get("recommendation", HOLD)
    if winner in (BASELINE, HOLD):
        return None
    return next((v for v in s.data.get("_variants", []) if v["variant_id"] == winner), None)


def public_data(s: Snapshot) -> dict:
    """Snapshot fields safe for the owner. Exclude internal prompts and original skill bodies."""
    return {key: val for key, val in s.data.items() if not key.startswith("_")}


def files(s: Snapshot) -> dict[str, bytes]:
    """Reconstruct artifacts for this owner's experiment, never from a URL path."""
    d = public_data(s)
    status = s.state.value
    costs_known = [t.usage.cost_usd for t in s.trace if t.tool in {
        "run_task", "evaluate_result", "plan", "optimize"}]
    cost = s.spent_usd if costs_known and None not in costs_known else None
    token_complete = [t for t in s.trace if t.usage.input_tokens is not None
                      and t.usage.output_tokens is not None]
    bench = {
        "schema_version": "1.1", "experiment_id": s.experiment_id,
        "state": status, "plan": s.plan.model_dump(mode="json"), "decision": s.decision,
        "approved": s.approved, "tasks": s.tasks, "calls": s.calls,
        "elapsed_ms": s.elapsed_ms, "observed_incremental_cost_usd": cost,
        "known_cost_subtotal_usd": s.spent_usd,
        "cost_basis": "additional_spend_limit_not_vendor_invoice", "billed_cost_usd": None,
        "known_tokens": sum(t.usage.input_tokens+t.usage.output_tokens for t in token_complete)
        if token_complete else None, "token_measurements": len(token_complete),
        "trace": [t.model_dump(mode="json") for t in s.trace], **d,
    }
    trace = [f'| {i} | {_cell(t.tool)} | {_cell(t.purpose)} | {t.status} | {t.duration_ms} |'
             for i, t in enumerate(s.trace, 1)]
    table = [f'| {_cell(row["name"])} | {row["passed"]}/{row["total"]} | {row["unknown"]} | '
             f'{row["mean_readability"] if row["mean_readability"] is not None else "미판정"} |'
             for row in d.get("ranking", [])]
    lines = ["# Skill Fusion 실험 보고서", "", f'실험: {s.experiment_id} · {status}',
             f'유형: {_cell(d.get("execution_kind","미확인"))} · {s.plan.provider} / {_cell(s.plan.model_id)}',
             "", f'**추천:** {_cell(d.get("recommendation", HOLD))}',
             _cell(d.get("reason", "")), _cell(d.get("stop_reason", "")), "",
             f"편집 {s.tasks}회 · 도구·모델 총 {s.calls}회 · {s.elapsed_ms} ms",
             f'추가 지출 설정(USD): {cost if cost is not None else "미확인"} · 실제 청구액 미확인 · 구독료 별도',
             f'관측 토큰: {bench["known_tokens"] if token_complete else "미확인"} ({len(token_complete)}호출) · '
             f'판정: {_cell(s.plan.control_model_id or s.plan.model_id)}',
             "", "| 방식 | 필수 조건 통과 | 미판정 | 가독성(5점) |", "|---|---:|---:|---:|",
             *table, "", "## 관찰과 다음 행동", "",
             *["- " + _cell(x) for x in d.get("observations", [])],
             "", "## 한계", "", *["- " + _cell(w) for w in d.get("warnings", [])],
             "", "## 실행 순서", "", "| 순서 | 도구 | 목적 | 상태 | ms |", "|---|---|---|---|---:|", *trace,
             "", "실제 출력과 각 판정의 근거는 benchmark.json에서 확인할 수 있습니다.", ""]
    result = {
        "REPORT.md": "\n".join(lines),
        "benchmark.json": _json(bench),
        "provenance.json": _json({"experiment_id": s.experiment_id,
                                   "candidates": d.get("candidates", []),
                                   "excluded": d.get("excluded", []),
                                   "cases": d.get("cases", []),
                                   "revisions": d.get("revisions", [])}),
        "REVIEW-PROMPT.md": (
            "# 적용 전 검토\n\n이 파일들은 자동 실행용이 아닙니다. 기술 문서 편집의 원문과 결과를 대조하고 "
            "수치·URL·인용 범위·비교 조건을 확인하세요. 스킬의 위험한 명령, 설정 충돌, 접근 권한, "
            "재배포 조건을 검토하고 실제 사용자 승인을 받기 전에는 적용·설치하지 마세요.\n"),
    }
    selected = _selected(s)
    originals = [v for v in s.data.get("_variants", []) if v["kind"] == "original"]
    if selected and originals and all(v.get("license_text") and v.get("license_id") == "MIT" for v in originals):
        result["SKILL.md"] = selected["content"]
        result["LICENSES.txt"] = "\n\n".join(
            v["url"] + "\n" + v["license_text"] +
            (("\n" + v["notice"]) if v.get("notice") else "") for v in originals)
    return {name: value.encode("utf-8") for name, value in result.items()}


def export_result(req: ExportIn, s: Snapshot) -> ExportOut:
    if req.experiment_id != s.experiment_id or req.recommendation_id != s.data.get("recommendation"):
        raise ValueError("Export scope mismatch.")
    names = ["bundle.zip", *files(s)]
    return ExportOut(artifact_ids=names, download_urls=[
        f"/experiments/{s.experiment_id}/files/{quote(name)}" for name in names])


def bundle(payload: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        for name, body in payload.items():
            archive.writestr(name, body)
    return out.getvalue()
