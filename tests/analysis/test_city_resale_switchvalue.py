from datetime import date

import pytest

from scripts.analysis.city_resale_switchvalue import Fit, decide, features, outcomes

F = {"A": 1, "B": 1, "D": 1, "N": 1, "R": 1}
X = (1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0)


def test_one_month_has_one_vote_and_needs_36_nonempty():
    m = Fit()
    m.add("empty", [])
    for i in range(35):
        m.add(i, [(X, (1, -1))] * 10)
    assert m.estimate(X) is None
    m.add(35, [(X, (-1, 1))])
    assert m.estimate(X)["B"] == [round(34 / 36, 9), -round(34 / 36, 9)]


def test_strict_outcome_cutoffs_and_no_other_city_labels():
    source = {
        date(2021, m, 1): {"public_by_day": "2021-08-16", "ticks": {"a": [1001]}}
        for m in range(2, 8)
    }
    batch = {"a": (1, X), "not_read": (-1, X)}
    info = {"issued_on": "2021-09-17", "reference_month": "2021-08"}

    def run(w):
        return outcomes(source, "2021-01-12", batch, {"a"}, w)

    assert run(info)[0][1][0] == -1
    for changes in ({"issued_on": "2021-08-16"}, {"reference_month": "2021-07"}):
        with pytest.raises(ValueError, match="unavailable"):
            run(info | changes)


def test_utility_requires_both_payoffs_and_keeps_magnitude_control():
    assert decide(F, {"B": [1, 0]})["B"] == 1
    p = decide(F, {"B": [1, -1]})
    assert p["C"] == -0.5 and p["T"] == 0.5
    assert decide(F, {"B": [1, 1]})["B"] == -0.5
    assert decide(F, {"B": [0, 1]})["B"] == 1
    assert decide(dict(F, B=-0.5), None)["H"] == -0.5


def test_other_city_means_exclude_self():
    def row(a):
        return {"forecast_pct": dict(F, A=a), "ticks": (999, 1001)}

    old = {"a": row(-1), "b": row(1)}
    new = {"a": row(1), "b": row(1)}
    c = {
        date(2023, m, 1): {"public_by_day": "2023-05-01", "ticks": {"a": [999]}}
        for m in range(1, 5)
    }
    info = {"issued_on": "2023-05-17", "reference_month": "2023-04"}
    batch = features(old, new, info, c)
    assert set(batch) == {"a"}
    assert batch["a"][1][4:] == (-1, -1, 1, 1, 1, 1, 1)
