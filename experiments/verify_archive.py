"""Post-freeze offline regression. No model invocation and no change to archived answers."""
from hashlib import sha256
import json
from pathlib import Path

from checks.calibrate import calibrate
from checks.evaluation import run_checks
from evals.cases import load_cases

ROOT = Path(__file__).resolve().parents[1]
NARROW = "checker/provider-rubric-only-b7628754785241d7bf10baa55e6f1d72.json"
ORIGINAL = "checker/provider-03f9a82731534afe87a5453867b7ba7a.json"
REVIEW = "review/3403e7fd2ee5485a91117c1389bc9287/review.json"


def checked(name: str) -> Path:
    p = ROOT / "runs" / name
    if p.resolve() != p or not p.is_relative_to(ROOT / "runs"):
        raise PermissionError("Invalid archive path")
    return p


def verify():
    original = sha256(checked(ORIGINAL).read_bytes()).hexdigest()
    assert original == "7631ad55feeea79c1d4bab600d86fbaeec1066830e8cc23d52a3be57fc903fd3"
    archive = json.loads(checked(NARROW).read_bytes())
    present = calibrate(approved=False)
    keys = lambda r: (r["case_id"], r["case_sha256"], r["answer_sha256"])
    current = {keys(r): r["code_passed"] for r in present["rows"]}
    assert len(current) == len(archive["rows"]) == 10
    controls = []
    for row in archive["rows"]:
        keep = current[keys(row)]
        value = keep and row["semantic_passed"]
        controls.append({"case_id": row["case_id"], "answer_sha256": row["answer_sha256"],
                         "expected": row["expected"], "original_code": row["code_passed"],
                         "current_code": keep, "unchanged_semantics": row["semantic_passed"],
                         "combined": value, "matches": value == row["expected"]})
    v1 = {c.case_id: c for c in load_cases("dev", archived_v1=True)}
    review = json.loads(checked(REVIEW).read_bytes())
    examples = []
    for r in review["rows"]:
        k = r["key"].split(":")[1]
        assert sha256(r["answer"].encode()).hexdigest() == r["answer_sha256"]
        keep = all(c.passed for c in run_checks(v1[k], r["answer"]))
        examples.append({"key": r["key"], "answer_sha256": r["answer_sha256"],
                         "current_code": keep, "combined": keep and r["grade"]["semantic_passed"]})
    return {"model_calls": 0, "original_sha256": original, "control_source": NARROW,
            "development_source": REVIEW, "controls": controls, "examples": examples}


if __name__ == "__main__":
    result = verify()
    checked("checker/quote-regression.json").write_bytes(
        (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode())
    print("new model calls", result["model_calls"])
    print("same control cases & answers by hash", len(result["controls"]))
    print("combined matches", sum(c["matches"] for c in result["controls"]))
    print("v1 pass", sum(c["combined"] for c in result["examples"]), "/", len(result["examples"]))
