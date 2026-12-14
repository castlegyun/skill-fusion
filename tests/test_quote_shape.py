"""Apostrophe typography alone is not a semantic or literal failure."""
from itertools import product

import pytest

from checks.evaluation import run_checks
from engine.schemas import Case


def quote_pass(source, result, terms=()):
    doc = Case(case_id="shape", split="dev", provenance="ai-generated", source=source,
               instruction="직접 인용의 범위를 유지하세요.", must_preserve=list(terms))
    return next(item.passed for item in run_checks(doc, result) if item.name == "quotes")


PAIRS = ["“”", "‘’", '""', "''"]


@pytest.mark.parametrize(("before", "after"), list(product(PAIRS, repeat=2)))
def test_shape_equivalent(before, after):
    given = before[0] + "한정 시험" + before[1]
    other = after[0] + "한정 시험" + after[1]
    assert quote_pass("여기는 " + given + "이다.", other + "이라는 명칭", [given])


@pytest.mark.parametrize("out", [
    "제한된 시험", "“제한된” 시험", '"제한된 시험은"', "‘제한된  시험’",
    "'제한된 검증'", "“제한된 시험", "제한된 시험’", "“제한된 시험'",
])
def test_removed_changed_or_shifted_fails(out):
    assert not quote_pass("“제한된 시험”", out)


def test_english_apostrophes_and_multiple_korean_spans():
    assert quote_pass("Don't accept the vendor's claim.", "주의하세요.")
    assert quote_pass("‘don't panic’", "\"don't panic\"")
    assert quote_pass("‘갑’과 “을”", "'갑'과 '을'")
    assert not quote_pass("‘갑’과 “을”", "'갑과 을'")
    assert not quote_pass("‘갑’과 “을”", "'갑'과 을")
