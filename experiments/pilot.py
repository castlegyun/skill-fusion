"""Approval-gated first-day paired comparison. No training or holdout access."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from engine.providers import DEFAULT_MODELS, invoke
from engine.report import files, decide
from engine.schemas import CallSpec, FetchIn, FetchOut, FlowError, Plan, State
from engine.tasks import case_meta, next_pair, work_one
from evals.cases import load_cases
from sources.public import fetch_skill
from sources.snapshot import PINS
from state.store import Store

ROOT = Path(__file__).resolve().parents[1]
GOAL = "수치·URL·인용·제한 조건은 유지하고 기술 문서를 초보자도 쉽게 읽도록 편집해 줘."


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=DEFAULT_MODELS, default="codex_cli")
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args()
    url = next(iter(PINS))
    plan = Plan(goal=GOAL, provider=args.provider, model_id=DEFAULT_MODELS[args.provider],
                candidate_urls=[url], description="detailed", mode="dev", improve=False)
    print("개발 3개 × 무스킬·plain-language, 외부 편집 6 + 익명 판정 6, 구독 추가 지출 0원 조건")
    print(f"provider={plan.provider}; model={plan.model_id}; source={url}", flush=True)
    if not args.approved:
        print("승인 전: 실행하지 않았습니다.")
        return
    root = ROOT / "runs" / "pilot"
    for folder in (ROOT / "runs", root, ROOT / ".work"):
        folder.mkdir(exist_ok=True)
        if folder.resolve() != folder:
            raise PermissionError("폴더 경계 오류")
    owner = "local-pilot"
    store = Store("sqlite:///" + (ROOT / ".work" / "pilot.sqlite3").as_posix())
    cases = load_cases("dev", archived_v1=True)
    s = store.create(owner, plan)
    eid = s.experiment_id
    run = root / eid
    run.mkdir()
    s = store.update(eid, owner, state=State.DISCOVERING)
    s = store.update(eid, owner, state=State.WAITING_APPROVAL, patch={
        "cases": case_meta(cases), "execution_kind": "실제 로컬 구독 CLI · 개발 문제",
        "outputs": [], "candidates": [], "warnings": [
            "개발 3개에 한정한 탐색 결과입니다. 미공개 최종 문제는 사용하지 않았습니다.",
            "동일 공급자 내 같은 설정을 사용했습니다. 전역 지침 영향과 판정 과잉 가능성이 있습니다.",
        ], "started_utc": datetime.now(timezone.utc).isoformat(),
    })
    s = store.approve(eid, owner)
    try:
        found = FetchOut.model_validate(store.execute(eid, owner, CallSpec(
            key="public:plain-language", tool="fetch_skill", purpose="동일 커밋의 원문과 라이선스 확인",
            input_summary=url, max_ms=15000), lambda: fetch_skill(FetchIn(url=url))))
        if found.status != "success" or found.license_status != "allowed":
            raise FlowError("candidate", "검증된 공개 원본을 읽을 수 없습니다.")
        variants = [
            {"name": "무스킬", "variant_id": "none", "content": "", "kind": "baseline"},
            {**found.model_dump(mode="json"), "variant_id": "p1", "kind": "original"},
        ]
        meta = found.model_dump(mode="json", exclude={"content", "license_text", "notice"})
        s = store.update(eid, owner, patch={"_variants": variants, "candidates": [meta]})
        while pair := next_pair(s, cases, variants):
            s = work_one(store, s, owner, *pair, invoke=invoke)
            t = s.trace[-1]
            print(eid, t.key, t.status, t.duration_ms, "ms", flush=True)
        scores, recommendation, reason = decide(s.data["outputs"], variants, len(cases))
        s = store.update(eid, owner, state=State.WAITING_REVIEW, patch={
            "ranking": scores, "recommendation": recommendation, "reason": reason})
    except FlowError as exc:
        s = store.load(eid, owner)
        if s.state == State.BENCHMARKING:
            s = store.update(eid, owner, state=State.FAILED, patch={"stop_reason": exc.message})
        print("stopped:", exc.code, exc.message, flush=True)
    finally:
        s = store.load(eid, owner)
        for name, data in files(s).items():
            if name in {"benchmark.json", "REPORT.md", "provenance.json"}:
                (run / name).write_bytes(data)
        print("result", str(run.relative_to(ROOT)), s.state, s.tasks, s.calls, flush=True)
        store.close()
    if s.state != State.WAITING_REVIEW:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
