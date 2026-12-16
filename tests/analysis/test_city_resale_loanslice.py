from fractions import Fraction

import pytest

from scripts.analysis.city_resale_loanslice import decide, interval
from scripts.analysis.run_city_resale_loanslice_source import credit, parse


def test_negative_and_nonpositive_denominator():
    assert interval([-6, 2], [8, 2]) == (Fraction(-8, 6), Fraction(-4, 10))
    assert interval([10, 1], [1, 1]) is None
    assert interval([16, 1], [8, 1])[0] > 1


@pytest.mark.parametrize("s", [-1, 1])
def test_conflict_requires_local_nonconfirmation(s):
    f = decide(-2 * s, 1000, s, -s)
    assert f["P"] == s and f["X"] == -2 * s and f["T"] == -2 * s
    assert decide(-2 * s, 1000 - s, s, -s)["P"] == -2 * s
    assert decide(-2 * s, 1000 + s, s, -s)["X"] == s
    assert decide(2 * s, 1000, s, -s)["T"] == -s


def test_missing_or_agreeing_signs():
    assert set(decide(2, 999, -1, 0).values()) == {2}
    assert set(decide(0, 999, 1, -1).values()) == {0}
    f = decide(2, 999, -1, -1)
    assert f["C"] == f["S"] == -1 and f["P"] == 2


def test_bind_to_nearest_total_not_yoy_or_older_sentence():
    row = {
        "observation_month": "2021-04",
        "snapshot_sha256": "a",
        "flows": {"monthly": credit._amount("减少", "10", "亿元")},
    }
    text = "当月人民币贷款增加8亿元。4月份人民币贷款增加1.20万亿元,同比少增100亿元。分部门看,住户贷款增加20亿元,其中,短期贷款增加30亿元,中长期贷款减少10亿元;"
    assert parse(text, row)["monthly"]["flow_yi"] == 12000
    with pytest.raises(ValueError):
        parse(text.replace("4月份", "5月份"), row)
    with pytest.raises(ValueError):
        parse(text.replace("减少10", "增加10"), row)


def test_purpose_exception_not_a_zero():
    row = {
        "observation_month": "2022-04",
        "snapshot_sha256": credit.UNSPLIT_SHA,
        "reason": "purpose_breakdown_not_term",
        "flows": {},
    }
    assert parse("", row) == {}
    with pytest.raises(ValueError):
        parse("", {**row, "snapshot_sha256": "z"})
