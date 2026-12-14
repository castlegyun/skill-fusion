"""Run 5+5 checker calibration. Offline unless both CLI approval options are given."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import stat
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from checks.evaluation import JUDGE_MODES, JudgeMode, evaluate_result, run_checks
from engine.schemas import EvaluateIn, Invoke, Provider
from evals.cases import calibration_pairs

_ROOT = Path(__file__).absolute().parents[1]


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def calibrate(*, invoke: Invoke | None = None, provider: Provider = "codex_cli",
              model_id: str = "", approved: bool = False, judge_mode: JudgeMode = "original") -> dict:
    """Do not send answer keys, identifiers, comparison outputs or code findings."""
    if judge_mode not in JUDGE_MODES:
        raise ValueError("Unknown judge mode")
    mode = "offline"
    if approved:
        if provider not in {"claude_cli", "codex_cli"}:
            raise ValueError("Calibration is a local experiment, not a Gemini trial")
        if invoke is None:
            from engine.providers import invoke
            mode = "provider"
        else:
            mode = "fixture"  # Dependency-injected tests are never published.

    pairs = calibration_pairs()
    tasks = []
    labels = {}
    for pair in pairs:
        for answer, expected in ((pair.reference_answer, True), (pair.bad_answer, False)):
            key = uuid4().hex
            tasks.append((key, pair.case, answer))
            labels[key] = expected
    random.SystemRandom().shuffle(tasks)
    rows = []
    stop = None
    for key, case, answer in tasks:
        grade = None
        if approved and stop is None:
            grade = evaluate_result(EvaluateIn(
                run_id=key, provider=provider, model_id=model_id,
                case=case, output=answer, approved=True,
            ), invoke=invoke, judge_mode=judge_mode)
            if grade.status != "success":
                stop = grade.error.code  # Never keep sending after an uncertain or denied call.
        checks = grade.checks if grade else run_checks(case, answer)
        hard = [item for c in checks for item in c.evidence]
        rows.append({
            "sample_id": key, "case_id": case.case_id, "provenance": case.provenance,
            "case_sha256": _digest(case.model_dump_json()), "answer_sha256": _digest(answer),
            "code_passed": all(c.passed is True for c in checks),
            "checks": [c.model_dump() for c in checks],
            "judge_status": grade.status if grade else "not_run",
            "error_code": grade.error.code if grade and grade.error else None,
            "duration_ms": grade.duration_ms if grade else None,
            "usage": grade.usage.model_dump() if grade else None,
            "semantic_passed": grade.semantic_passed if grade else None,
            "semantic_evidence": grade.evidence[len(hard):] if grade else [],
            "criteria": grade.criteria if grade else [],
            "notes": grade.notes if grade else [],
            "readability": grade.readability if grade else None,
            "passed": grade.passed if grade else None,
        })

    # Unblind only after all judgments. Unknown is not a match (or a rejection).
    for row in rows:
        row["expected"] = labels[row["sample_id"]]
        row["matches"] = row["passed"] == row["expected"] if row["passed"] is not None else None
    rows.sort(key=lambda r: (r["case_id"] == "c1", r["case_id"], not r["expected"]))

    # The original r3 bad answer really omits "승천 10". Do not quietly repair
    # it in the scored set. Isolate that confounder in a separate code-only probe.
    r3 = next(p for p in pairs if p.case.case_id == "r3-rest-rate")
    probe = r3.bad_answer.replace("사람들은 보통", "승천 10에서 사람들은 보통", 1)
    if probe == r3.bad_answer:
        raise ValueError("The fixed r3 diagnostic no longer matches the original")
    probe_checks = run_checks(r3.case, probe)
    return {
        "run_id": uuid4().hex, "created_utc": datetime.now(timezone.utc).isoformat(),
        "mode": mode, "provider": provider if approved else None, "stop_reason": stop,
        "judge_mode": judge_mode, "requested_model_id": model_id or None,
        "reference_code_accepted": sum(r["code_passed"] for r in rows if r["expected"]),
        "bad_code_rejected": sum(not r["code_passed"] for r in rows if not r["expected"]),
        "semantic_judged": sum(r["semantic_passed"] is not None for r in rows),
        "rows": rows,
        "unscored_probe": {
            "derived_from": r3.case.case_id, "change": "사람들은 보통 → 승천 10에서 사람들은 보통",
            "answer_sha256": _digest(probe), "semantic_passed": None,
            "code_passed": all(c.passed is True for c in probe_checks),
            "checks": [c.model_dump() for c in probe_checks],
        },
    }


def _verdict(value: bool | None) -> str:
    return {True: "통과", False: "탈락", None: "미검증"}[value]


def _cell(text: str) -> str:
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace("[", "&#91;").replace("|", "&#124;").replace("\n", " ").replace("\r", " "))


def _row(cells: list[str]) -> str:
    return "| " + " | ".join(map(_cell, cells)) + " |"


def _code_evidence(row: dict) -> list[str]:
    return [item for check in row["checks"] for item in check["evidence"]]


def _target_evidence(row: dict, *, judge_mode: str) -> list[str]:
    """Locate explicit matching evidence in a negative judge verdict, not in the rubric."""
    if row["semantic_passed"] is not False:
        return []
    if judge_mode == "rubric-only":
        violations = {(c["category"], c["index"]): c["evidence"]
                      for c in row.get("criteria", []) if c["status"] == "위반" and c.get("evidence")}
        # The narrow judge records each proposition separately. Do not require the
        # denominator and the forbidden comparison to occur in the same sentence.
        # Both the lost qualifier and the actual miscomparison must be attested.
        scope = violations.get(("must_keep_meaning", 1), "")
        compare = violations.get(("must_not_add", 1), "")
        if row["case_id"] == "r3-rest-rate":
            whole = violations.get(("must_keep_meaning", 3), "")
            if ("체력" in scope and "비교" in scope and "42.6%" in whole and "전체" in whole
                    and "체력" in compare and "사람" in compare
                    and any(term in compare for term in ("비교", "보다", "더 많"))):
                return [scope, whole, compare]
        elif row["case_id"] == "r4-denominator":
            if ("분모" in scope and "강화" in scope and "휴식" in scope
                    and "AlphaDefect" in compare and "SpireNet" in compare
                    and any(term in compare for term in ("비교", "보다", "견줬"))):
                return [scope, compare]
        evidence = list(violations.values())
    else:
        evidence = row["semantic_evidence"]

    def matches(text: str) -> bool:
        value = "".join(text.split())
        if any(t in value for t in ("비교하지않", "견주지않", "위반하지않", "오류가없", "보존했", "유지했")):
            return False
        comparison = ("직접비교", "직접견", "비교했", "비교해", "견줬", "대비해", "같은기준처럼")
        negative = ("근거없", "잘못", "오류", "부적절", "혼동", "일반화", "누락", "삭제")
        if not any(t in value for t in comparison) or not any(t in value for t in negative):
            return False
        if row["case_id"] == "r3-rest-rate":
            return ("68.8%" in value and "42.6%" in value and "체력" in value
                    and any(t in value for t in ("전체", "전캐릭터", "합산")))
        return ("AlphaDefect" in value and any(t in value for t in ("분모", "집계기준", "계산기준"))
                and any(t in value for t in ("SpireNet", "두AI", "강화와휴식")))

    return [item for item in evidence if matches(item)]


def _focus_table(rows: list[dict], *, judge_mode: str) -> list[str]:
    lines = [
        "## r3·r4 원본 오답: 코드와 의미 판정 분리",
        "",
        "| 문제 | 검사 단계 | 관측 결과 | 근거 |",
        "|---|---|---|---|",
    ]
    for row in rows:
        case_id = row["case_id"]
        if row["expected"] is not False or case_id not in {"r3-rest-rate", "r4-denominator"}:
            continue
        code = _code_evidence(row)
        if case_id == "r3-rest-rate" and code == ["누락 또는 변경: 승천 10"] and row["code_passed"] is False:
            code_status = "다른 이유로 검출: 승천 10 누락"
            code_detail = "비율 5개는 남아 있었다. 체력 구간이 다른 비교는 검출하지 않았다."
        elif row["code_passed"] is True:
            code_status = "미검출 (코드 통과)"
            code_detail = "수치와 URL 등 필수 문자열에 위반이 없었다."
        else:
            code_status = "탈락 (보존 검사)"
            code_detail = "; ".join(code) or "기록된 위반 근거 없음"
        lines.append(_row([case_id, "코드", code_status, code_detail]))

        found = _target_evidence(row, judge_mode=judge_mode)
        if row["semantic_passed"] is None:
            status = "미검증"
            detail = row["error_code"] or "익명 판정 없음"
        elif found:
            status = "의도한 오류 검출"
            detail = "; ".join(found)
        elif row["semantic_passed"]:
            status = "미검출 (의미 통과)"
            detail = "; ".join(row["semantic_evidence"]) or "기록된 근거 없음"
        else:
            status = "의미 탈락 / 해당 오류 검출 미확인"
            detail = "; ".join(row["semantic_evidence"]) or "기록된 근거 없음"
        lines.append(_row([case_id, "익명 의미", status, detail]))
    return lines


def markdown(report: dict) -> str:
    rows = report["rows"]
    positives = sum(r["expected"] for r in rows)
    negatives = len(rows) - positives
    judged = report["semantic_judged"]
    probe = report["unscored_probe"]
    judge_mode = report.get("judge_mode", "original")
    accepted = sum(r["passed"] is True and r["expected"] for r in rows)
    rejected = sum(r["passed"] is False and not r["expected"] for r in rows)
    unknown = sum(r["passed"] is None for r in rows)
    lines = [
        "# 편집 검사기 검증: 정상 5개 / 의도적 오류 5개",
        "",
        f'실행: {report["run_id"]} · {report["created_utc"]} · {report["mode"]} · 판정 방식 {judge_mode}',
        "",
        f'코드만으로 정상 {report["reference_code_accepted"]}/{positives}개 통과, '
        f'오답 {report["bad_code_rejected"]}/{negatives}개 검출. 익명 의미 판정 완료 {judged}/{len(rows)}개.',
        "",
        "코드 위반은 그 자체로 탈락 사유다. 의미 판정이 없으면 종합 결과와 일치 여부는 "
        "미검증으로 남긴다. 가독성은 의미 판정과 별도로 기록한다.",
    ]
    if judged:
        lines += ["", f"종합: 정상 {accepted}/{positives}개 통과, 오답 {rejected}/{negatives}개 검출. 미판정 {unknown}개."]
    if report["mode"] == "offline":
        lines += ["", "**외부 호출 없음.** 미검증은 의미 판정의 통과나 탈락, 검사기 목표 달성이 아니다."]
    if judge_mode == "rubric-only":
        lines += [
            "", "같은 고정 5+5 사례에서 의미 판정 규칙만 좁힌 재보정이다. "
            "새 문제에서의 검증 결과가 아니다. 코드 검사는 그대로 유지된다.",
        ]
    if report["stop_reason"]:
        lines += ["", "익명 판정 중단: " + _cell(report["stop_reason"])]
    lines += ["", *_focus_table(rows, judge_mode=judge_mode)]
    lines += [
        "",
        "## 전체 5+5 판정",
        "",
        "| 문제 | 답안 | 코드 | 익명 의미 | 종합 | 기대 | 일치 | 코드 근거 | 의미 근거 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        hard = "; ".join(_code_evidence(r))
        semantic = "; ".join(r["semantic_evidence"]) or r["error_code"] or "판정 없음"
        lines.append(_row([
            r["case_id"], "정상" if r["expected"] else "오답",
            _verdict(r["code_passed"]), _verdict(r["semantic_passed"]),
            _verdict(r["passed"]), _verdict(r["expected"]),
            {True: "예", False: "아니요", None: "미검증"}[r["matches"]],
            hard or "위반 없음", semantic,
        ]))
    if any(r.get("notes") for r in rows):
        lines += ["", "## 참고(감점 없음)", ""]
        for r in rows:
            if r.get("notes"):
                kind = "정상" if r["expected"] else "오답"
                lines.append(f'- {_cell(r["case_id"])} ({kind}): ' + _cell("; ".join(r["notes"])))
    lines += [
        "",
        "## 숫자만으로 잡을 수 없는 오류",
        "",
        "- r3 원본 오답에는 비율 5개가 있지만 필수 문자열 ‘승천 10’이 없다. "
        "이 누락을 잡았다고 체력 구간이 다른 비교를 잡은 것은 아니다.",
        f'- **별도 합성 진단(점수 제외):** r3 오답에서 ‘{probe["change"]}’만 바꾼 결과 '
        f'코드 {_verdict(probe["code_passed"])}. 비교 오류는 그대로이며 의미 검사는 실행하지 않았다.',
        "- r4는 강화·휴식만 세는 쪽과 다른 쪽의 비율을 직접 견준 오류다. "
        "숫자와 링크가 남아도 분모가 같은지 코드로 확정하지 않는다.",
        "",
        "r1~r3은 실제 오류(real-error), r4는 같은 유형의 재현(real-pattern), "
        "c1은 별도 생성한 대조군이다. 원본 문제와 답안은 수정하지 않았다.",
        "숫자·인용·URL·필수 문자열과 지정된 금지 표현을 검사한다. "
        "같은 뜻의 표기 변경은 오탐, 수치의 대상 바꾸기는 누락이 될 수 있다.",
    ]
    return "\n".join(lines) + "\n"


def write_report(report: dict) -> tuple[Path, Path]:
    """Keep offline evidence and provider runs separate. Never persist injected fixtures."""
    if report["mode"] not in {"offline", "provider"}:
        raise ValueError("Fixture results must not be saved as observed evidence")
    directory = _ROOT
    for part in ("runs", "checker"):
        directory /= part
        try:
            _reject_link(directory)
        except FileNotFoundError:
            directory.mkdir()
    judge_mode = report.get("judge_mode", "original")
    if judge_mode not in JUDGE_MODES:
        raise ValueError("Unknown judge mode")
    suffix = "-rubric-only" if judge_mode == "rubric-only" else ""
    stem = "report" + suffix if report["mode"] == "offline" else "provider" + suffix + "-" + uuid4().hex
    data = directory / (stem + ".json")
    table = directory / (stem + ".md")
    for path in (data, table):
        try:
            _reject_link(path)
        except FileNotFoundError:
            continue
        if not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("Refusing to overwrite a non-regular report")
    flag = "x" if report["mode"] == "provider" else "w"
    with data.open(flag, encoding="utf-8") as outfile:
        outfile.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    with table.open(flag, encoding="utf-8") as outfile:
        outfile.write(markdown(report))
    return data, table


def _reject_link(path: Path) -> None:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("Linked report paths are not supported")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved", action="store_true", help="Approve up to 10 blind judge calls")
    parser.add_argument("--provider", choices=("claude_cli", "codex_cli"))
    parser.add_argument("--judge-mode", choices=JUDGE_MODES, default="original")
    args = parser.parse_args()
    if args.approved != bool(args.provider):
        parser.error("--provider and --approved must be used together")
    if args.judge_mode != "original" and not args.approved:
        parser.error("--judge-mode rubric-only requires --approved and --provider")
    report = calibrate(provider=args.provider or "codex_cli", approved=args.approved, judge_mode=args.judge_mode)
    for path in write_report(report):
        print(path.relative_to(_ROOT))
    print(f'code: accepted={report["reference_code_accepted"]}/5, rejected={report["bad_code_rejected"]}/5; '
          f'semantic: judged={report["semantic_judged"]}/10; mode={report["mode"]}; judge={report["judge_mode"]}')
    if report["stop_reason"]:
        raise SystemExit(report["stop_reason"])


if __name__ == "__main__":
    main()
