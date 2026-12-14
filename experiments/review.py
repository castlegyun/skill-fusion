"""Review six real pilot outputs under a new, blinded rubric; never edit the pilot."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
import json
from pathlib import Path
from uuid import uuid4

from checks.evaluation import evaluate_result
from engine.providers import invoke
from engine.schemas import EvaluateIn
from evals.cases import load_cases

ROOT = Path(__file__).resolve().parents[1]
PILOT = "6ffbcbe9b680480db1851dd5828c6779"


def cell(text):
    return escape(str(text)).replace("|", "&#124;").replace("\r\n", "\n").replace("\n", "<br>")


def render(report):
    lines = [
        "# 개발 출력 6개 · 사람 대조용", "",
        "원래 10개 보정 답과 다른 개발 문제에서 실제 CLI로 새로 편집한 답입니다. "
        "기존 파일을 보존하고 지침명과 채택 여부를 가린 채 좁힌 판정만 새로 호출했습니다. "
        "같은 데이터를 사용한 10개 재보정과 별개입니다. 독립적인 사람 검토는 아직 하지 않았습니다.",
        "", f"출력 원본: {report['source']} · SHA-256: {report['source_sha256']}", "",
        "원문 줄바꿈은 셀 안에서 줄바꿈 태그로 표시합니다. 정확한 문자열과 해시는 review.json에 있습니다.",
        "", "| 사례·조건 | 답 원문 | 판정 | 근거 | 참고(감점 없음) | 사람 확인 |",
        "|---|---|---|---|---|---|",
    ]
    for row in report["rows"]:
        g = row["grade"]
        detail = [f"{c['rule']} → {c['status']}: {c['evidence']}" for c in g["criteria"]]
        detail += [str(c) for c in g["checks"] if not c.get("passed")]
        verdict = {True: "통과", False: "탈락", None: "미판정"}[g["passed"]]
        if g["error"]:
            detail += [g["error"]["code"]]
        lines.append("| " + " | ".join(map(cell, [row["key"], row["answer"], verdict,
                     "\n".join(detail), "\n".join(g["notes"]) or "없음", "□"])) + " |")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved", action="store_true")
    args = parser.parse_args()
    if not args.approved:
        print("기존 개발 답 6개를 좁힌 기준으로 판정합니다. 승인 전 호출 없음.")
        return
    source = ROOT / "runs" / "pilot" / PILOT / "benchmark.json"
    dest = ROOT / "runs" / "review" / uuid4().hex
    if source.resolve() != source or dest.resolve() != dest:
        raise PermissionError("경로 경계 오류")
    raw = source.read_bytes()
    bench = json.loads(raw)
    plan = bench["plan"]
    cases = {c.case_id: c for c in load_cases("dev", archived_v1=True)}
    if (bench["experiment_id"] != PILOT or len(bench["outputs"]) != 6
            or {r["key"] for r in bench["outputs"]} !=
            {f"dev:{key}:{v}" for key in cases for v in ("none", "p1")}
            or not all(r["task_status"] == "success" for r in bench["outputs"])
            or plan["provider"] != "codex_cli" or plan["model_id"] != "gpt-6.3-astra"):
        raise ValueError("원본 식별 실패")
    dest.mkdir(parents=True)
    report = {"source": source.relative_to(ROOT).as_posix(), "source_sha256": sha256(raw).hexdigest(),
              "judge_mode": "rubric-only", "provider": plan["provider"], "model_id": plan["model_id"],
              "started_utc": datetime.now(timezone.utc).isoformat(), "rows": []}
    for row in bench["outputs"]:
        case = cases[row["case_id"]]
        text = row["output"]
        instruction = f"{case.instruction}\n공통 편집 목표: {plan['goal']}"
        req = EvaluateIn(run_id=row["run_id"], case=case.model_copy(update={"instruction": instruction}),
                         output=text, provider=plan["provider"], model_id=plan["model_id"], approved=True)
        g = evaluate_result(req, invoke=invoke, judge_mode="rubric-only")
        report["rows"].append({"key": row["key"], "run_id": row["run_id"], "answer": text,
                               "answer_sha256": sha256(text.encode()).hexdigest(),
                               "grade": g.model_dump(mode="json")})
        (dest / "review.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", "utf8")
        (dest / "review.md").write_text(render(report), "utf8")
        print(row["key"], g.status, g.passed, len(g.criteria), "criteria", len(g.notes), "notes", flush=True)
        if g.status != "success":
            print("중단:", g.error.code if g.error else "unknown")
            break
    print(dest.relative_to(ROOT))


if __name__ == "__main__":
    main()
