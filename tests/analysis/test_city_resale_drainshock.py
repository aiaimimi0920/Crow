from datetime import date

from scripts.analysis.city_resale_drainshock import (
    ceiling,
    choose,
    pair,
    prediction,
    severity,
)


def test_strict_half_drop_accounts_for_report_precision():
    assert severity("drain_week", [-500, -1]) == [999, 1]
    assert severity("drain_week", [-501, -500]) == [1001, 999]
    assert severity("gj", [-51, -50]) == [1010, 990]
    assert severity("drain_month", [-50, 0]) == [990, -10]


def test_source_priority_is_not_biggest_signal():
    a = {"cities": {"北京": {"used": [-5, 0], "longer": True}}}
    b = {"cities": {"北京": {"used": [-80, -70], "longer": True}}}
    w = {"drain_month": a, "drain_week": None, "gj": b}
    z = choose(w, "北京", True)
    assert z["source"] == "drain_month" and not z["alarm"]
    w["drain_month"] = None
    assert choose(w, "北京", True)["both"]
    assert not choose(w, "北京", False)["alarm"]


def test_attenuation_changes_only_size():
    c: dict = {
        "observed_pct": 0.1,
        "observed_sign": 1,
        "rank": None,
        "forecast_pct": dict.fromkeys("NLJA", 2.0),
    }
    z = prediction(c, {"alarm": True, "severe": False, "both": False})
    assert [z["forecast_pct"][a] for a in "APBCD"] == [2, 2, 2, -1, 1]
    assert z["forecast_sign"]["D"] == 1
    assert c["forecast_pct"]["A"] == 2


def test_gj_stale_and_wrong_vendor_excluded():
    def row(day, months):
        return {
            "source": "GJ",
            "ready": day,
            "listed": day,
            "end": day,
            "cover": day,
            "vendor": "v",
            "code": day,
            "cities": {"北京": [3 * months, 10, months]},
            "demand": {"北京": [-80, -3]},
        }

    a, b = row("2023-02-05", 100), row("2023-03-05", 102)
    t = date(2023, 3, 12)
    assert pair([a, b], t)["cities"]["北京"]["longer"]
    assert pair([a, dict(b, vendor="other")], t) is None
    assert pair([a, dict(b, end="2023-02-20")], t) is None


def test_upper_bound_is_not_combined_positive():
    rows = [
        {"source": "drain_week", "large": 1100, "net": 1},
        {"source": "gj", "large": 550, "net": -1},
    ]
    assert ceiling(rows) == {"best_joint_net": 1, "best_worst_source": 0}
