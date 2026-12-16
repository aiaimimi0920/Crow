from datetime import date

import numpy as np
import pytest

from scripts.analysis import city_resale_shock as m
from src.analysis.six_month.contracts import add_months


def test_first_threshold_and_order():
    ticks = np.array([[9, -10, 11], [10, -20, 0], [-9, 9, 0]])
    assert m.first(ticks).tolist() == [-1, 1, 0]
    assert m.first(ticks[:, ::-1]).tolist() == [1, -1, 0]


def test_cross_pool_means():
    pool = np.array([[10, 10, 10], [-5, 0, 5], [0, 0, 0]])
    train = m.design(pool, None, [0] * 4)
    np.testing.assert_allclose(train[0, 5:8], [0.25, 0, 0])
    hold = m.design(pool, pool[:1], [0] * 4)
    np.testing.assert_allclose(hold[0, 5:8], [0.5, 1 / 3, 1 / 3])


def test_macro_release_and_missing():
    w = {"origin": "2020-06-12", "issued_on": "2020-06-15"}
    r = {
        "observation_month": "2020-04",
        "public_by_day": "2020-06-14",
        **dict.fromkeys(m.FIELDS, 100),
    }
    r[m.FIELDS[-1]] = 0
    assert m.demand([r], w) == pytest.approx([np.tanh(1)] * 3 + [1])
    for change in (
        {"observation_month": "2020-03"},
        {"public_by_day": w["issued_on"]},
        {m.FIELDS[1]: None},
    ):
        assert m.demand([r | change], w) == [0] * 4


def test_gradient_and_symmetric_fit():
    rng = np.random.default_rng(42)
    x = rng.normal(size=(90, 5))
    y = rng.choice([0, 1, -1], len(x))
    b = m.fit(x, y, 3)
    p = m.probabilities(x @ b.T)
    np.testing.assert_allclose(p.sum(axis=1), 1)
    np.testing.assert_allclose(
        (p[:, 1:] - np.eye(3)[y, 1:]).T @ x + 3 * b, 0, atol=1e-8
    )
    np.testing.assert_allclose(m.fit(x, -y, 3), b[::-1], atol=1e-8)


def test_alarm_not_direction_and_incomplete():
    p = m.decide(1, [0.4, 0.2, 0.4], [0.6, 0.1, 0.3], [0] * 4, 1)
    assert p["B"] == p["L"] == -0.5 and p["C"] == p["F"] == p["D"] == 1
    assert m.decide(1, [0.5, 0, 0.5], [1, 0, 0], [-1] * 4, 0)["B"] == 1
    assert set(m.decide(0, [0, 0, 1], [0, 1, 0], [1] * 4, -1).values()) == {0}


def test_strict_maturity_and_future_mutation():
    dates = [add_months(date(2015, 1, 1), i) for i in range(50)]

    def book(names):
        return {
            q: {
                "public_by_day": str(add_months(q, 1).replace(day=16)),
                "ticks": {k: [1000 + j] for j, k in enumerate(names)},
            }
            for q in dates
        }

    own = book(["A"])
    peers = book(["B", "C"])
    schedule = [
        {
            "origin": str(q.replace(day=12)),
            "reference_month": str(add_months(q, -1))[:7],
            "issued_on": str(q.replace(day=16)),
        }
        for q in dates[3:44]
    ]
    values = list(m.stream(schedule, own, peers, ["A"], []))
    assert values[-2] is None and values[-1]["history"] == 36
    peers[dates[43]]["ticks"]["B"] = [1100]
    repeated = list(m.stream(schedule, own, peers, ["A"], []))
    np.testing.assert_equal(values[-1]["p"]["B"], repeated[-1]["p"]["B"])
    peers[dates[41]]["public_by_day"] = schedule[-1]["issued_on"]
    with pytest.raises(ValueError, match="unpublished"):
        m.tape(peers, ["B"], dates[41], schedule[-1]["issued_on"], True)
    with pytest.raises(ValueError, match="reserved"):
        list(m.stream(schedule, own, peers, ["B"], []))
