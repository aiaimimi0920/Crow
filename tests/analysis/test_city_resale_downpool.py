from datetime import date
from statistics import mean

import pytest

from scripts.analysis.city_resale_downpool import Pool, affinity, state
from scripts.analysis.run_city_resale_downpool import score
from src.analysis.six_month.contracts import add_months


def test_affinity_boundary_and_independent_weight():
    assert affinity(0, 1, 16) == 0
    assert affinity(0.1, 0.1, 36) == 1
    assert affinity(0, 0.5, 2) == pytest.approx(0.5)
    assert affinity(0.4, 0.8, 4) == pytest.approx(affinity(0.8, 0.4, 2) ** 2)


def test_training_and_weight_thresholds_are_both_required():
    model = Pool(set("ab"), set("xy"))
    for i in range(23):
        model.log.append((str(i), 1, 0, 2, 2))
    order = {"x": -0.5, "y": 0.5}
    assert model.predict(((1, 0), order))[1] == {}
    model.log.append(("23", 1, 1, 2, 0))
    info, pred = model.predict(((1, 1), order))
    assert info["mass"]["P"] == 2
    assert info["rates"]["P"] == pytest.approx(1 / 6)
    assert mean(row["P"] for row in pred.values()) == pytest.approx(1 / 6)
    assert pred["x"]["P"] < pred["x"]["A"] < pred["y"]["P"]
    model.log[-1] = ("23", 0.5, 1, 1, 0)
    info, pred = model.predict(((1, 1), order))
    assert info["mass"]["P"] < 2 and set(pred["x"]) == {"B", "D"}


def test_no_history_ranks_preserve_all_ties():
    model = Pool({"a"}, {"x", "y"})
    model.log = [(str(i), 1, 0, 1, i % 2) for i in range(24)]
    _, pred = model.predict(((1, 0), {"x": 0, "y": 0}))
    assert pred["x"] == pred["y"] == dict.fromkeys("PABCD", 0.5)
    with pytest.raises(ValueError, match="unexpected targets"):
        model.predict(((1, 0), {"a": 0}))


def test_observed_breadth_needs_six_published_months_and_uses_all_cities():
    m = date(2013, 6, 1)
    days = [add_months(m, i) for i in range(-5, 1)]
    cal = {d: (add_months(d, 1), {"a": 1000, "b": 1001}) for d in days}
    w = {
        "issued_on": "2013-07-12",
        "cities": {"a": {"forecast_sign": {"J": -1}}, "b": {"forecast_sign": {"J": 1}}},
    }
    assert state(w, cal, m, {"a", "b"}) == ((0.5, 0.5), {"a": 0})
    assert state(w, cal, days[-2], {"a", "b"}) is None
    cal[m] = date(2013, 7, 13), cal[m][1]
    with pytest.raises(ValueError, match="future"):
        state(w, cal, m, {"a", "b"})


def test_unscored_is_not_zero_probability():
    assert score([])["brier"] is None
    assert score([(0.0, 1)])["brier"] == 1
