from datetime import date

import pytest

from scripts.analysis.city_reliability import History, forecast, replay, strata
from scripts.analysis.city_reliability_metrics import probability, summary
from scripts.analysis.run_city_reliability import recovered
from src.analysis.six_month.contracts import add_months

GROUPS = {"one": ("a", "b", "c", "d")}


def rows(count=80, day=12):
    windows, warnings = [], []
    for i in range(count):
        at = add_months(date(2014, 1, day), i)
        windows.append(
            {
                "origin": str(at.replace(day=12)),
                "issued_on": str(at),
                "target_month": str(add_months(at, 6))[:7],
                "label_ready": str(add_months(at, 7).replace(day=16)),
                "visible_through": str(add_months(at, -2 if day == 12 else -1))[:7],
                "cities": {
                    k: {
                        "forecast_pct": {"union": u},
                        "observed_pct": y,
                        "observed_sign": y,
                    }
                    for k, u, y in (
                        ("a", 1, -1),
                        ("b", 0.2, 1),
                        ("c", -1, -1),
                        ("d", 0, 1),
                    )
                },
            }
        )
        warnings.append({"a": True, "b": False, "c": None, "d": None})
    return windows, warnings


def test_label_release_on_issue_day_counts_but_tomorrow_does_not():
    for stage, day, start in (("initial", 12, 43), ("revision", 16, 42)):
        ws, flags = rows(45, day)
        calls = replay(ws, GROUPS, flags, stage)
        assert calls[start - 1]["cities"]["a"]["pooled"] is None
        cell = calls[start]["cities"]["a"]
        p = cell["pooled"]
        assert p["months"] == 36 and p["through"] == ws[35]["origin"]
        assert p["counts"] == {"base": (72, 108), "small": (36, 72), "risk": (36, 72)}
        assert cell["excluded"]["counts"]["risk"] == (36, 36)
        assert cell["forecast_pct"]["candidate"] == 1
        assert calls[start]["cities"]["d"]["pooled"] is None


def test_unreleased_and_current_outcomes_cannot_change_the_fit():
    ws, flags = rows(45)
    before = replay(ws, GROUPS, flags, "initial")
    for w in ws[36:]:
        w["cities"]["a"].update(observed_pct=1, observed_sign=1)
    after = replay(ws, GROUPS, flags, "initial")
    assert before[43]["cities"]["a"]["pooled"] == after[43]["cities"]["a"]["pooled"]
    assert before[44]["cities"]["a"]["pooled"] != after[44]["cities"]["a"]["pooled"]
    assert before[44]["cities"]["a"]["excluded"] == after[44]["cities"]["a"]["excluded"]


def test_excluded_fit_needs_36_months_with_a_nonflat_city():
    ws, flags = rows(44)
    for k in ("b", "c"):
        ws[0]["cities"][k]["forecast_pct"]["union"] = 0
    cells = replay(ws, GROUPS, flags, "initial")[-1]["cities"]
    assert cells["a"]["pooled"]["months"] == 36
    assert cells["a"]["excluded"] is None
    assert cells["b"]["excluded"]["months"] == 36


def test_empty_stratum_uses_base_and_strictly_below_half_flips():
    h = History(months=36)
    h.rows["all"], h.wins["all"] = 100, 60
    assert h.estimate(-2, True)["p"]["risk"] == 61 / 102
    h.rows["high"], h.wins["high"] = 10, 5
    assert forecast(-2, True, h, h)["forecast_pct"]["candidate"] == -2
    h.wins["high"] -= 1
    assert forecast(-2, True, h, h)["forecast_pct"]["candidate"] == 1
    assert strata(0.3, None) == ("all", "large", "normal")
    assert strata(-0.3, True) == ("all", "large", "high")
    assert strata(0.299, False) == ("all", "small", "high")


def test_brier_excludes_missing_probabilities_not_direction_rows():
    ws, flags = rows()
    calls = replay(ws, GROUPS, flags, "initial")
    g = summary(calls)
    assert g["pooled"]["n"] == (80 - 43) * 3
    assert g["n"] == 320 and g["scores"]["candidate"]["directional_n"] == 240
    assert g["pooled"]["risk"]["capture"] == 1.0
    assert g["pooled"]["risk"]["false_alarms"] == 37
    assert g["pooled"]["risk"]["high"]["mean_p"] == 0.5
    with pytest.raises(ValueError, match="no fitted"):
        probability(calls[:43], "pooled")


def test_reject_maturity_replays_overlap_and_wrong_prior():
    ws, flags = rows(44)
    with pytest.raises(ValueError, match="premature"):
        History().add(ws[0], GROUPS["one"], ws[0]["issued_on"])
    with pytest.raises(ValueError, match="disjoint"):
        replay(ws, {**GROUPS, "other": GROUPS["one"]}, flags, "initial")
    with pytest.raises(ValueError, match="warning release"):
        recovered(ws[0], ws[1])
    ws[4]["label_ready"] = ws[4]["issued_on"]
    with pytest.raises(ValueError, match="unaligned"):
        replay(ws, GROUPS, flags, "initial")
