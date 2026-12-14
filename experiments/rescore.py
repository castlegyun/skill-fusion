"""Recompute literal checks only. Keep the original outputs, judge grades and files intact."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path

from checks.evaluation import run_checks
from engine.tasks import case_meta
from evals.cases import load_cases

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "dd2e3241cddb468cb81d6b07c4fe2afc"


def main():
    folder = ROOT / "runs" / "baseline" / SOURCE
    path = folder / "benchmark.json"
    out = folder / "quote-rescore.json"
    if path.resolve() != path or out.resolve() != out or out.exists():
        raise PermissionError("Original or result path is unsafe or already exists")
    original = path.read_bytes()
    bench = json.loads(original)
    dev = load_cases("dev")
    if bench["experiment_id"] != SOURCE or case_meta(dev) != bench["cases"]:
        raise ValueError("Development cases changed")
    cases = {c.case_id: c for c in dev}
    revised = []
    for answer in bench["outputs"]:
        raw = answer["output"]
        checks = run_checks(cases[answer["case_id"]], raw)
        new_code = all(c.passed is True for c in checks)
        semantic = answer["semantic_passed"]
        revised.append({
            "key": answer["key"], "answer_sha256": sha256(raw.encode()).hexdigest(),
            "original_passed": answer["passed"], "semantic_passed_unchanged": semantic,
            "old_quote": next(c["passed"] for c in answer["checks"] if c["name"] == "quotes"),
            "new_quote": next(c.passed for c in checks if c.name == "quotes"),
            "passed": new_code and semantic if semantic is not None else None,
            "new_checks": [c.model_dump() for c in checks],
        })
    data = {"source_id": SOURCE, "source_sha256": sha256(original).hexdigest(),
            "rule": "matched quote delimiters may differ; preserve enclosed text and boundaries",
            "new_provider_calls": 0, "rows": revised}
    with out.open("xb") as dst:
        dst.write((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    assert path.read_bytes() == original
    for row in revised:
        print(row["key"], "initial", row["original_passed"], "rejudged", row["passed"],
              "semantic", row["semantic_passed_unchanged"])
    print("Original SHA-256", data["source_sha256"], "unchanged; provider calls 0")


if __name__ == "__main__":
    main()
