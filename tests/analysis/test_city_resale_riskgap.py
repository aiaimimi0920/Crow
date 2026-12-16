from fractions import Fraction

from scripts.analysis.city_resale_riskgap import decide, random_control, snapshot


def test_percentile_excludes_self_and_uses_ties():
    def c(v):
        return {"forecast_pct": {"D": -1}, "risk": {"H": v, "A": v}}

    q = snapshot({"a": c(0.3), "b": c(0.3 + 1e-11), "c": c(0.2)})
    assert q["a"][1]["H"] == (0.3, Fraction(3, 4))
    assert not snapshot({"only": c(0.4)})


def test_same_sign_hold_and_opposed_calls():
    old = (2, {"H": (0.2, 0.3), "A": (0.3, 0.4)})
    new = (-1, {"H": (0.25, 0.5), "A": (0.29, 0.5)})
    p, tag = decide({"D": -1, "N": -1}, old, new, 1001)
    assert tag == "11" and p["B"] == p["H"] == p["P"] == p["R"] == 2
    assert p["Y"] == -1
    assert decide({"D": 2, "N": 2}, old, old, 990)[1] is None
    assert decide({"D": 2, "N": 2}, None, old, 990)[1] is None


def test_random_selection_keeps_side_and_month():
    def cell(tag, s):
        return {"risk_gap": tag, "forecast_sign": {"D": s}, "observed_sign": 1}

    r = random_control(
        [{"cities": {"a": cell("11", 1), "b": cell("00", 1), "c": cell("11", -1)}}]
    )
    assert r["expected"] == "0" and r["full"] == r["partial"] == 1
