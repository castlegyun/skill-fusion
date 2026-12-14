"""Fixed data, isolation and calibration bookkeeping (no external provider)."""
import json

import pytest
import yaml

from checks.calibrate import calibrate, markdown, write_report
from checks.evaluation import run_checks
from engine.schemas import Error, ModelResult
from evals import cases


def test_dev_isolated_from_final_and_control(monkeypatch):
    read = cases._read
    files = []

    def watched(*parts):
        files.append(parts)
        return read(*parts)

    monkeypatch.setattr(cases, "_read", watched)
    dev = cases.load_cases("dev")
    assert files == [("dev.yaml",)]
    assert [c.case_id for c in dev] == ["d1", "d2", "d3"]
    for document, row in zip(dev, yaml.safe_load(read("dev.yaml")), strict=True):
        assert document.split == "dev" and document.provenance == "ai-generated"
        assert all(check.passed for check in run_checks(document, row["reference_answer"]))
        assert "reference_answer" not in document.model_dump()
    with pytest.raises(ValueError):
        cases.load_cases("../real")
    assert files == [("dev.yaml",)]


def test_final_includes_real_provenance_and_parses_quoted_rules_without_label_leaks():
    final = cases.load_cases("final")
    assert [c.case_id for c in final] == [
        "r1-ai-first-hire", "r2-microsoft-agents", "r3-rest-rate", "r4-denominator"
    ]
    assert [c.provenance for c in final] == ["real-error"] * 3 + ["real-pattern"]
    assert all(c.split == "final" and c.must_preserve and c.must_keep_meaning for c in final)
    assert "안녕하세요" in final[0].must_not_add[0]
    assert "사람들은 보통" in final[2].must_not_add[1]
    assert all(token not in c.model_dump_json() for c in final
               for token in ["hermes-book", "reference_answer", "bad_answer", "## 원문"])
    final[0].must_preserve.clear()
    assert cases.load_cases("final")[0].must_preserve


def test_original_literals_and_diagnostic_use_distinct_answers():
    original = cases.calibration_pairs()
    assert len(original) == 5 and original[-1].case.split == "control"
    for pair in original:
        assert all(c.passed for c in run_checks(pair.case, pair.reference_answer))
    failures = [{c.name for c in run_checks(p.case, p.bad_answer) if not c.passed} for p in original]
    assert {"numbers", "quotes", "forbidden_terms"} <= failures[0]
    assert {"numbers", "forbidden_terms"} <= failures[1]
    assert failures[2] == {"must_preserve"} and "승천 10" not in original[2].bad_answer
    assert failures[3] == set()
    assert "urls" in failures[4]

    report = calibrate(invoke=lambda _: pytest.fail("unapproved model"))
    assert report["mode"] == "offline" and len(report["rows"]) == 10
    assert report["reference_code_accepted"] == 5 and report["bad_code_rejected"] == 4
    assert report["semantic_judged"] == 0
    assert all(r["semantic_passed"] is r["passed"] is r["matches"] is None for r in report["rows"])
    r3 = next(r for r in report["rows"] if r["case_id"] == original[2].case.case_id and not r["expected"])
    assert not r3["code_passed"] and report["unscored_probe"]["code_passed"]
    assert r3["answer_sha256"] != report["unscored_probe"]["answer_sha256"]
    assert "미검증" in markdown(report)


def test_calibration_sends_each_answer_once_without_labels_and_keeps_fixtures_out_of_runs():
    prompts = []

    def grading_fixture(req):
        prompts.append(req.prompt)
        # Arbitrary stub, not a semantic quality claim.
        return ModelResult(output='{"semantic_passed":true,"readability":3,"evidence":["fixture"]}')

    report = calibrate(approved=True, invoke=grading_fixture)
    assert report["mode"] == "fixture"
    assert len(set(prompts)) == len(prompts) == 10
    assert all(word not in prompt for prompt in prompts for word in
               ("real-error", "real-pattern", "bad_answer", "reference_answer", "hermes-book"))
    sent = [json.loads(prompt.splitlines()[-1]) for prompt in prompts]
    assert all("case_id" not in data and "expected" not in data for data in sent)
    expected = [a for pair in cases.calibration_pairs() for a in (pair.bad_answer, pair.reference_answer)]
    assert sorted(d["output"] for d in sent) == sorted(expected)
    with pytest.raises(ValueError):
        write_report(report)


def test_permission_failure_stops_calibration_no_fake_calls_or_dropped_rows():
    calls = []

    def unavailable(req):
        calls.append(req)
        return ModelResult(status="failed", error=Error(code="auth", message="not available"))

    report = calibrate(approved=True, invoke=unavailable)
    assert len(calls) == 1 and report["stop_reason"] == "auth" and report["semantic_judged"] == 0
    assert len(report["rows"]) == 10 and sum(r["judge_status"] == "not_run" for r in report["rows"]) == 9
    assert all(r["matches"] is None for r in report["rows"])



def test_report_keeps_original_r3_literal_failure_separate_from_judge_evidence():
    report = calibrate()
    rows = {r["case_id"]: r for r in report["rows"] if not r["expected"]}
    initial = markdown(report)
    assert "| r3-rest-rate | 코드 | 다른 이유로 검출: 승천 10 누락 |" in initial
    assert "| r3-rest-rate | 익명 의미 | 미검증 |" in initial
    assert "| r4-denominator | 코드 | 미검출 (코드 통과) |" in initial
    assert "| r4-denominator | 익명 의미 | 미검증 |" in initial
    # Test report classification only; the sentences below are not observed grades.
    rows["r3-rest-rate"].update(semantic_passed=False, semantic_evidence=["‘승천 10’이 빠졌다."])
    rows["r4-denominator"].update(semantic_passed=False, semantic_evidence=[
        "AlphaDefect는 분모가 다른 두 AI를 근거 없이 직접 비교하지 않았다.",
    ])
    uncertain = markdown(report)
    assert "| r3-rest-rate | 익명 의미 | 의미 탈락 / 해당 오류 검출 미확인 |" in uncertain
    assert "| r4-denominator | 익명 의미 | 의미 탈락 / 해당 오류 검출 미확인 |" in uncertain

    rows["r3-rest-rate"]["semantic_evidence"] = [
        "체력 구간 68.8%와 사람 전체 42.6%를 직접 비교해 근거 없는 결론을 냈다.",
    ]
    rows["r4-denominator"]["semantic_evidence"] = [
        "분모가 다른 두 AI를 직접 비교해 AlphaDefect가 덜 강화한다고 일반화했다.",
    ]
    confirmed = markdown(report)
    assert "| r3-rest-rate | 익명 의미 | 의도한 오류 검출 |" in confirmed
    assert "| r4-denominator | 익명 의미 | 의도한 오류 검출 |" in confirmed


def test_rubric_calibration_preserves_all_case_pairs_and_records_notes_separately():
    prompts = []

    def fixture(req):
        payload = json.loads(req.prompt.splitlines()[-1])
        prompts.append(payload)
        criteria = [
            {"category": category, "index": i, "status": "지킴", "evidence": "형식만 확인하는 모의 근거"}
            for category in ("must_keep_meaning", "must_not_add")
            for i, _ in enumerate(payload[category], 1)
        ]
        return ModelResult(output=json.dumps({"criteria": criteria, "readability": 4, "notes": ["모의 참고"]}))

    report = calibrate(approved=True, invoke=fixture, judge_mode="rubric-only")
    assert report["judge_mode"] == "rubric-only" and report["mode"] == "fixture"
    assert report["semantic_judged"] == len(prompts) == 10
    assert all("case_id" not in p and "expected" not in p for p in prompts)
    assert all(r["criteria"] and r["notes"] == ["모의 참고"] for r in report["rows"])
    assert all("모의 참고" not in " ".join(r["semantic_evidence"]) for r in report["rows"])
    rendered = markdown(report)
    assert "같은 고정 5+5 사례" in rendered and "새 문제에서의 검증 결과가 아니다" in rendered
    assert "## 참고(감점 없음)" in rendered and "모의 참고" in rendered
    with pytest.raises(ValueError):
        write_report(report)
