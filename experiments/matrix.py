"""One factor at a time. Real local developer runs only, no access to final cases."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from uuid import uuid4

from engine.report import files
from engine.freeze import source_hashes
from engine.schemas import FlowError, Plan, State
from engine.service import Service
from experiments.pilot import GOAL
from sources.snapshot import PINS
from state.policy import ACTIVE

ROOT = Path(__file__).resolve().parents[1]
ARMS = {
    "A": ("claude_cli", "detailed", True),
    "B": ("claude_cli", "short", True),
    "C": ("codex_cli", "detailed", True),
    "D": ("claude_cli", "detailed", False),
}


def run_arm(service, root, label, dataset, fingerprints):
    editor, description, improve = ARMS[label]
    owner = "local-comparison"
    plan = Plan(goal=GOAL, provider=editor, control_model_id="gpt-6.3-astra", mode="dev",
                candidate_urls=[next(iter(PINS))], description=description, improve=improve)
    s = service.plan(owner, plan)
    eid = s.experiment_id
    path = root / (label + "-" + eid)
    path.mkdir()
    service.store.update(eid, owner, patch={"comparison_arm": label, "dev_file_sha256": dataset,
                                           "engine_sha256": fingerprints})
    print(label, eid, s.plan.model_id, s.plan.control_model_id, description, improve, flush=True)
    s = service.approve(eid, owner)
    try:
        for _ in range(150):
            if s.state not in ACTIVE:
                break
            prior = s.calls
            s = service.step(eid, owner)
            for t in s.trace[prior:]:
                print(label, t.key, t.status, t.duration_ms, "ms", t.usage.model_id, flush=True)
        else:
            service.pause(eid, owner)
            raise RuntimeError("No progress within step bound")
    except FlowError as error:
        print(label, "interrupted", error.code)
    finally:
        s = service.store.load(eid, owner)
        for name, data in files(s).items():
            if name in {"benchmark.json", "REPORT.md", "provenance.json"}:
                (path / name).write_bytes(data)
        print(label, s.state, s.tasks, s.calls, s.data.get("recommendation"), flush=True)
    assert all(c["split"] == "dev" for c in s.data["cases"])
    return s.state == State.WAITING_REVIEW


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved", action="store_true")
    parser.add_argument("--arms", nargs="+", choices=ARMS, default=list(ARMS))
    args = parser.parse_args()
    if len(set(args.arms)) != len(args.arms):
        parser.error("Duplicate conditions are not allowed")
    print({k: ARMS[k] for k in args.arms}, "planner/judge/optimizer: gpt-6.3-astra; candidate:", next(iter(PINS)))
    if not args.approved:
        print("미승인: 모델과 외부 도구를 호출하지 않습니다.")
        return
    uid = uuid4().hex
    root = ROOT / "runs" / "matrix" / uid
    dev = ROOT / "evals" / "dev.yaml"
    if root.resolve() != root or dev.resolve() != dev:
        raise PermissionError("경로 경계 오류")
    digest = sha256(dev.read_bytes()).hexdigest()
    root.mkdir(parents=True)
    print("batch", uid, "dev", digest, flush=True)
    fingerprints = source_hashes()
    service = Service(f"sqlite:///./.work/matrix-{uid}.db")
    try:
        for label in args.arms:
            if sha256(dev.read_bytes()).hexdigest() != digest or source_hashes() != fingerprints:
                raise ValueError("Data changed; stopping rather than mixing versions")
            if not run_arm(service, root, label, digest, fingerprints):
                print("다른 조건을 계속 호출하지 않고 중단합니다.")
                raise SystemExit(2)
    finally:
        service.close()


if __name__ == "__main__":
    main()
