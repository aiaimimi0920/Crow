from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_resale_rankreliability import (
    Rates,
    bands,
    block_bounds,
    classify,
    replay,
)
from src.analysis.six_month.contracts import add_months


def test_rank_ties_and_edges():
    assert bands(dict(enumerate([1, 1, 1, 1, 2, 2, 2, 2]))) == dict(
        enumerate([1, 1, 1, 1, 3, 3, 3, 3])
    )
    assert set(bands(dict.fromkeys(range(9), 0)).values()) == {2}


def test_just_released_label_not_fitted_or_own_target_used():
    def day(i):
        return add_months(date(2015, 1, 1), i)

    cal: dict = {day(i): (day(i + 1).replace(day=15), {}) for i in range(-5, 60)}
    groups = {"joint": [0, 1, 2, 3], "market16": [4, 5, 6, 7], "donors": [0, 1]}
    panel: list[dict] = []
    for i in range(52):
        cs = {
            k: {
                "forecast_sign": {"J": 1},
                "forecast_pct": dict.fromkeys("NLJ", 1),
                "observed_sign": 1,
                "observed_pct": 1,
                "rank": None,
            }
            for k in range(8)
        }
        panel.append(
            {
                "origin": str(day(i).replace(day=12)),
                "reference_month": str(day(i - 2))[:7],
                "issued_on": str(day(i).replace(day=12)),
                "cities": cs,
                "breadth": {k: {"near": 1, "months": 12, "majority": True} for k in cs},
            }
        )

    def run():
        return [
            w["cities"][0]["risk"]
            for w in replay({"groups": groups, "windows": panel}, cal, 2)
        ]

    result = run()
    assert not result[50] and result[51]["A"] == 1 / 98
    assert result[51]["P"] == pytest.approx((12 / 98) / 108)
    panel[43]["cities"][4]["observed_sign"] = -1
    panel[42]["cities"][0]["observed_sign"] = -1
    assert run() == result
    panel[42]["cities"][4]["observed_sign"] = -1
    assert run()[51]["A"] == 2 / 98
    assert run()[51]["P"] == pytest.approx((1 + 24 / 98) / 108)


def test_same_sign_minimum_and_reversed_order():
    cells = {
        k: {"forecast_sign": {"J": 1}, "forecast_pct": {"J": k + 1}} for k in range(8)
    }
    inputs = {k: {"near": k, "months": 12, "majority": True} for k in cells}
    w = {"cities": cells, "breadth": inputs}
    assert classify(w)[0] == (0, 0, 3, 1, (1, 0))
    cells[7]["forecast_sign"]["J"] = -1
    assert not classify(w)


def test_donor_clock_and_unseen_bin():
    with pytest.raises(ValueError):
        Rates(["a"], ["a"])
    r = Rates(["a"], ["b"])
    w = {
        "origin": "2019-01-12",
        "cities": {"a": {"forecast_sign": {"J": 1}, "observed_sign": -1}},
    }
    label = (0, 0, 1, 1, (1, 0))
    for _ in range(23):
        r.learn(w, {"a": label})
    r.learn(w, {})
    assert r.predict(label) == {}
    r.learn(w, {"a": label})
    assert r.predict(label)["A"] == 25 / 26
    assert r.predict(label)["P"] == pytest.approx((24 + 12 * 25 / 26) / 36)
    assert r.predict((2, 0, 2, -1, (-1, 2)))["P"] == 25 / 26


def test_blocks_use_actual_row_counts_not_all_origins():
    sums = np.array([[0.0, 2, 1], [0, 0, 0]])
    counts = np.array([4.0, 0])
    assert block_bounds(np.array([[0, 2]]), sums, counts) is None
    assert block_bounds(np.array([[1, 1]]), sums, counts) == {
        "A": [-0.5, -0.5],
        "B": [-0.25, -0.25],
    }
