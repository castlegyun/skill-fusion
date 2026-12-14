"""Bind the development-only decision to a human-readable final evaluation manifest."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from .schemas import FlowError, Snapshot

ROOT = Path(__file__).resolve().parents[1]
INPUTS = ("engine/runner.py", "engine/policy.py", "engine/providers.py", "engine/tasks.py",
          "engine/workflow.py", "engine/report.py", "checks/evaluation.py", "evals/cases.py",
          "evals/dev.yaml")


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def source_hashes() -> dict:
    values = {}
    for name in INPUTS:
        path = ROOT / name
        if path.resolve() != path:
            raise FlowError("boundary", "실험 코드 경로를 확인하세요.")
        values[name] = sha256(path.read_bytes()).hexdigest()
    return values


def freeze(s: Snapshot, chosen: list[dict]) -> dict:
    """Do not read final files, answers or prompts here."""
    intent = {
        "experiment_id": s.experiment_id, "plan": s.plan.model_dump(mode="json"),
        "judge_mode": s.data["judge_mode"], "development": s.data["dev_version"],
        "inputs": source_hashes(), "candidates": [
            {"id": v["variant_id"], "name": v["name"], "kind": v["kind"],
             "sha256": digest(v["content"]), "commit": v.get("sha")} for v in chosen],
    }
    stable = json.dumps(intent, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"manifest_sha256": digest(stable), **intent}


def verify(s: Snapshot):
    chosen = [v for v in s.data["_variants"] if v["variant_id"] in s.data["_frozen"]]
    if freeze(s, chosen) != s.data.get("frozen"):
        raise FlowError("changed", "실험 조건이 고정 기록과 달라 최종 평가를 중지합니다.", 409)
