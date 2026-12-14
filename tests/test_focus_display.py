"""The evidence display must not promote unrelated failures to targeted detections."""
import pytest

from checks.calibrate import _target_evidence


@pytest.mark.parametrize(("case_id", "scope", "comparison", "whole"), [
    ("r3-rest-rate", "체력 구간별 비교가 불가능한 제한을 생략함",
     "체력이 낮을 때 사람이 AI보다 덜 쉰다고 주장", "전체 42.6%를 구간 값으로 사용"),
    ("r4-denominator", "분모에 강화와 휴식만 들어가는 조건을 생략함",
     "AlphaDefect가 SpireNet보다 덜 한다고 직접 비교", ""),
])
def test_separate_scope_and_comparison_evidence(case_id, scope, comparison, whole):
    criteria = [{"category": "must_keep_meaning", "index": 1, "status": "위반", "evidence": scope},
                {"category": "must_keep_meaning", "index": 3, "status": "위반", "evidence": whole},
                {"category": "must_not_add", "index": 1, "status": "위반", "evidence": comparison}]
    row = {"semantic_passed": False, "case_id": case_id, "criteria": criteria}
    found = _target_evidence(row, judge_mode="rubric-only")
    assert scope in found and comparison in found
    criteria[-1]["status"] = "지킴"
    assert not _target_evidence(row, judge_mode="rubric-only")
    criteria[-1].update(status="위반", evidence="관련 없는 표현 변경")
    assert not _target_evidence(row, judge_mode="rubric-only")
