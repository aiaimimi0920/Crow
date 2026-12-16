from datetime import date

import numpy as np
import pytest

from scripts.analysis.city_lead import decide, order, project, score
from scripts.analysis.city_lead_metrics import changes
from src.analysis.six_month.contracts import add_months

GROUP = {"g": ("a", "b", "c", "d")}


def fixture(n=37):
    month = date(2020, 1, 1)
    cal = {}
    for i in range(-n + 1, 3):
        m = add_months(month, i)
        # b and c both lead a. Latest a is positive, peers are negative.
        vals = [1, -1, -1, 0] if not i else [0, 1, 1, 0]
        cal[m] = (
            add_months(m, 1).replace(day=16),
            {k: 100 + v for k, v in zip(GROUP["g"], vals, strict=True)},
        )
    return cal, {
        "origin": "2020-03-12",
        "issued_on": "2020-03-12",
        "visible_through": "2020-01",
        "visible_on": "2020-02-16",
        "target_month": "2020-09",
        "label_ready": "2020-10-16",
        "step_ready": "2020-03-16",
        "cities": {
            k: {
                "forecast_pct": {"union": 0.1},
                "forecast_sign": {"latest": int(np.sign(v - 100))},
                "warning": None,
                "observed_pct": -1,
                "observed_sign": -1,
                "observed_step_pct": 0,
            }
            for k, v in cal[month][1].items()
        },
    }


def test_lead_is_antisymmetric_and_excludes_coincident_trends():
    s = np.array([[1, 0], [1, 1], [-1, 1], [-1, -1]])
    assert order(s).tolist() == [[0, 5], [-5, 0]]
    np.testing.assert_array_equal(order(s[::-1]), -order(s))
    assert not order(np.ones((100, 4), dtype=int)).any()


def test_minimum_pairs_last_transition_and_no_self_vote():
    for n in (36, 37):
        cal, w = fixture(n)
        c = project(cal, GROUP, "initial", w)["cities"]["a"]
        if n == 36:
            assert c["lead_scores"] is None
            assert set(c["forecast_pct"].values()) == {0.1}
        else:
            assert c["lead_scores"] == {"b": 1, "c": 1, "d": 0}
            assert c["votes"] == {"leading": 2, "any": 2, "lagging": 0}
            assert c["forecast_pct"]["leading"] == -0.05


def test_future_releases_and_outcomes_do_not_affect_votes():
    cal, w = fixture()
    call = project(cal, GROUP, "initial", w)
    assert "observed_pct" not in call["cities"]["a"]
    cal[date(2020, 2, 1)][1]["b"] = 93
    c = w["cities"]["a"]
    c.update(observed_pct=1, observed_sign=1)
    assert project(cal, GROUP, "initial", w) == call
    g = changes([score(call, w)["cities"]["a"]], "leading")
    assert g["lost"] == 1 and g["step_hits"] == 0
    c["observed_step_pct"] = -0.5
    assert changes([score(call, w)["cities"]["a"]], "leading")["step_hits"] == 1
    w["step_ready"] = w["origin"]
    with pytest.raises(ValueError, match="clock"):
        score(call, w)


@pytest.mark.parametrize(
    ("u", "alert", "expected"),
    [(0, None, 0), (0.3, None, 0.3), (-0.3, False, -0.3), (0.4, True, -0.2)],
)
def test_risk_required_independent_of_control(u, alert, expected):
    c = decide(u, alert, {"leading": 0, "any": 3, "lagging": 2})
    assert c["forecast_pct"]["leading"] == u
    assert c["forecast_pct"]["lagging"] == expected


def test_no_cross_group_or_late_price():
    cal, w = fixture()
    with pytest.raises(ValueError, match="disjoint"):
        project(cal, {**GROUP, "copy": GROUP["g"]}, "initial", w)
    cal[date(2019, 12, 1)] = date(2020, 4, 1), {}
    with pytest.raises(ValueError, match="calendar"):
        project(cal, GROUP, "initial", w)
    assert project({}, GROUP, "initial", w) is None
