import pytest

from scripts.analysis.run_city_scenario_shift import decide, project, scenario


@pytest.mark.parametrize("p", [-1, 1])
def test_all_votes_required(p):
    votes = dict.fromkeys("SWC", -p)
    assert scenario(p, votes) == -p and scenario(0, votes) == 0
    for k in votes:
        for missing in (0, p):
            assert scenario(p, {**votes, k: missing}) == p


def test_scenario_replacement_not_city_override():
    old = dict.fromkeys("UFAQMB", 2.0)
    p = {"up": 0.8, "down": 0.7}
    assert decide(old, p, 1, -1)["forecast_pct"] == {**old, "T": -1, "N": 2, "S": 2}
    assert decide(old, {**p, "down": 0.2}, 1, -1)["forecast_pct"] == {
        **old,
        "B": -1,
        "T": -1,
        "N": 2,
        "S": -1,
    }
    with pytest.raises(ValueError, match="changed"):
        decide(old, {**p, "up": 0.2}, 1, -1)


def test_same_scenario_across_cities_no_target_needed():
    w = {
        "origin": "2020-05-12",
        "issued_on": "2020-05-12",
        "reference_month": "2020-03",
        "target_month": "2020-11",
        "votes": dict.fromkeys("SWC", -1),
        "cities": {
            c: {"forecast_pct": dict.fromkeys("UFAQMB", 2)} for c in ("甲", "乙")
        },
    }
    m: dict = {
        **w,
        "cities": {
            c: {"probabilities": {"P": 0.7, "up": 0.9, "down": p}}
            for c, p in (("甲", 0.6), ("乙", 0.4))
        },
    }
    out = project(w, m)
    assert out["R"] == -1
    assert [c["forecast_pct"]["B"] for c in out["cities"].values()] == [2, -1]
    m["cities"]["甲"]["probabilities"]["P"] = 0.3
    with pytest.raises(ValueError):
        project(w, m)
