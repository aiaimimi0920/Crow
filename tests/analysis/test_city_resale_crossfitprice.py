from datetime import date

import pytest

from scripts.analysis.city_resale_crossfitprice import (
    ARMS,
    CITIES_NEW,
    NEW,
    TRAIN,
    ranking,
    roll,
    source_pool,
    transfer,
)
from src.analysis.six_month.contracts import add_months


def test_training_pool_disjoint_and_no_primary_or_external():
    ids = {str(i): next(iter(TRAIN)) for i in range(36)}
    ids.update(x="primary", y="external")
    assert source_pool(ids, {"a": "0"}) == {str(i) for i in range(36)}
    with pytest.raises(ValueError, match="panel"):
        source_pool(ids, {"x": "0"})


def test_same_side_matching_separates_folds_and_skips_unmatched():
    def row(k, y, p, tick):
        return ("t", k, None, None, y, dict.fromkeys(ARMS, p), 1, tick)

    data = [
        row(CITIES_NEW[0], 1, 0.6, 2),
        row(CITIES_NEW[1], 0, 0.6, 1),
        row(NEW[0], 0, 0.7, 2),
        row(NEW[1], 0, 0.5, 4),
    ]
    assert ranking(data, True)["auc"]["B"] == 0.5
    assert ranking(data, False)["auc"]["B"] == 0
    assert ranking(data[:2], False)["auc"] is None


def test_source_maturity_and_alignment():
    t = date(2017, 1, 1)

    def month(i):
        return str(add_months(t, i))[:7]

    clock = {
        month(i) + "-12": {
            "origin": month(i) + "-12",
            "reference_month": month(i - 1),
            "target_month": month(i + 6),
            "issued_on": month(i) + "-15",
            "label_ready": month(i + 7) + "-15",
        }
        for i in range(9)
    }
    cal = {
        add_months(t, i): {"public_by_day": month(i + 1) + "-15", "ticks": {"a": [999]}}
        for i in range(1, 7)
    }
    tape = [(key, {"a": [1, 1] + [0] * 14}) for key in clock]
    result = list(roll(tape, cal, {"a"}, clock))
    assert [r[1] for r in result] == [0] * 8 + [1]
    with pytest.raises(ValueError, match="training clock"):
        transfer({"b": {"trained": 0}}, {}, None, 1)
