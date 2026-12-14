"""Small fixed editor, fixed blinded judge. No final access or training."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from engine.providers import invoke
from engine.report import files
from engine.schemas import FlowError, Plan, State
from engine.service import validate_db_url
from engine.tasks import case_meta, next_pair, work_one
from evals.cases import load_cases
from experiments.pilot import GOAL
from state.store import Store

ROOT = Path(__file__).resolve().parents[1]
JUDGE = {"provider": "codex_cli", "model_id": "gpt-6.3-astra"}
SMALL = {"provider": "claude_cli", "model_id": "claude-haiku-5-5"}


def inquiry(req):
    """Only the provider and ID of the blinded judge are held fixed across editors."""
    if req.role == "judge":
        req = req.model_copy(update=JUDGE)
    return invoke(req)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args()
    cases = load_cases("dev")
    source = ROOT / "evals" / "dev.yaml"
    root = ROOT / "runs" / "baseline"
    if root.resolve() != root or source.resolve() != source:
        raise PermissionError("경로 오류")
    digest = sha256(source.read_bytes()).hexdigest()
    print("3 dev only; no skill;", SMALL, "; blinded judge", JUDGE, "; set", digest)
    if not args.approved:
        print("승인 전. 외부 호출 없음")
        return
    plan = Plan(**SMALL, goal=GOAL, mode="dev", improve=False)
    store = Store(validate_db_url("sqlite:///./.work/dev-baseline.db"))
    owner = "local-development-only"
    eid = store.create(owner, plan).experiment_id
    target = root / eid
    target.mkdir(parents=True)
    variant = {"variant_id": "none", "name": "무스킬", "content": "", "kind": "baseline"}
    store.update(eid, owner, state=State.DISCOVERING)
    store.update(eid, owner, state=State.WAITING_APPROVAL, patch={
        "outputs": [], "dev_file_sha256": digest, "cases": case_meta(cases),
        "execution_kind": "실제 구독 CLI · 개발 무스킬 기준선",
        "judge": JUDGE, "judge_mode": "rubric-only", "warnings": [
            "새 개발 문제의 난이도 점검입니다. 후보 순위·최종 판정으로 쓰지 않습니다.",
            "전역 지침 혼입 가능성이 있어 깨끗한 기준선은 아닙니다."],
        "_variants": [variant],
    })
    s = store.approve(eid, owner)
    try:
        while pair := next_pair(s, cases, [variant]):
            s = work_one(store, s, owner, *pair, invoke=inquiry, judge_mode="rubric-only")
            t = s.trace[-1]
            print(eid, t.key, t.status, t.duration_ms, t.usage.model_id, flush=True)
        rows = s.data["outputs"]
        s = store.update(eid, owner, state=State.WAITING_REVIEW, patch={
            "reason": "개발 문제의 변별력 점검. 한 조건만 있어 순위는 매기지 않습니다."})
        print("pass", sum(x["passed"] is True for x in rows), "fail",
              sum(x["passed"] is False for x in rows), "unknown", sum(x["passed"] is None for x in rows))
    except FlowError as exc:
        print("stopped", exc.code, exc.message)
    finally:
        s = store.load(eid, owner)
        for name, body in files(s).items():
            if name in {"benchmark.json", "REPORT.md"}:
                (target / name).write_bytes(body)
        print("result", str(target.relative_to(ROOT)), s.state, s.tasks, s.calls)
        store.close()
    if s.state != State.WAITING_REVIEW:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
