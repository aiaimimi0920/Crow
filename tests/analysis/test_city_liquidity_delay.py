import pytest

from scripts.analysis.run_city_liquidity_delay import audit, decide, first, history


def window(m: int) -> dict:
    t = f"2025-{m:02}-12"
    return {
        "origin": t,
        "issued_on": t,
        "cities": {
            "a": {
                "signal": {
                    "state": "usable",
                    "last_day": t[:-2] + "05",
                    "end": "2024-12",
                    "ratio": True,
                }
            }
        },
    }


def test_delay_lookup_by_month_and_release_clock() -> None:
    a, b = window(1), window(4)
    h = history([a, b], "a")[b["origin"]]
    assert h[3]["origin"] == a["origin"] and h[2] is None
    b["cities"]["a"]["signal"]["last_day"] = b["issued_on"]
    with pytest.raises(ValueError, match="public"):
        history([a, b], "a")


def test_same_report_is_not_followup_evidence() -> None:
    rows = [
        {"origin": f"2025-{m:02}-12", "end": e, "net": v}
        for m, e, v in [(1, "a", 1), (2, "a", 1), (4, "b", -1), (7, "c", 1)]
    ]
    assert first(rows) == {"first": 2, "first_n": 2, "unique": 1, "unique_n": 3}


def test_must_have_all_seven_for_intersection() -> None:
    a, b = window(1), window(4)
    h = history([a, b], "a")[b["origin"]]
    f = dict.fromkeys("UQTDZBXN", -1)
    prior = {"eligible": True, "forecast_pct": {**f, "B": 0.5}}
    c = decide(f, prior, h)
    b["cities"]["a"] = {**c, "observed_pct": 1, "observed_sign": 1}
    assert c["forecast_pct"]["B"] == 0.5
    assert audit([b], "a", 3, False)["net"] == 1
    assert audit([b], "a", 3, True)["net"] == 0
    with pytest.raises(ValueError, match="unmatched"):
        decide(f, {**prior, "eligible": False}, h)
