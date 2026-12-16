from datetime import date, timedelta

from scripts.analysis.run_city_beijing_owner_quote import MONTH, decide, signal, votes


def week(d: date, q: int, n: int) -> dict:
    return {
        "quote": q,
        "units": n,
        "listed": d,
        "available": d + timedelta(days=1),
        "checked": date(2026, 12, 13),
    }


def test_clock_never_replaces_selected_pair() -> None:
    d = date(2021, 8, 8)
    at = date(2021, 8, 12)
    weeks = {d: week(d, 2700, 2000), d - MONTH: week(d - MONTH, 3000, 3500)}
    s = signal(weeks, at)
    assert (
        s["quote"] == s["units"] == -1
        and not s["actual_available"]
        and not s["delayed"]
    )
    weeks[d]["available"] = at
    assert signal(weeks, at)["state"] == "late"
    del weeks[d - MONTH]
    assert signal(weeks, at)["state"] == "missing_pair"
    assert signal(weeks, d + timedelta(days=1))["state"] == "no_recent_week"


def test_no_backfill_and_boundary() -> None:
    d = date(2021, 8, 8)
    at = date(2021, 8, 12)
    weeks = {d: week(d, 3001, 2000), d - MONTH: week(d - MONTH, 3000, 3500)}
    assert not votes(signal(weeks, at), -1)["quote"]
    weeks[d]["listed"] = at
    assert signal(weeks, at)["state"] == "no_recent_week"
    assert signal(weeks, d + timedelta(days=29))["state"] == "no_recent_week"


def test_reversal_requires_agreement_and_preserves_prior_change() -> None:
    f = dict.fromkeys("UQTDZB", 2)
    s = {"state": "proxy", "quote": -1, "units": -1, "age": 15, "delayed": True}
    prior = {**f, "X": 2, "N": 2}
    assert decide(f, prior, s)["forecast_pct"]["B"] == -1
    assert decide(f, prior, {**s, "units": 1})["forecast_pct"]["B"] == 2
    assert decide(f, {**prior, "N": -1}, s)["forecast_pct"]["B"] == -1
    assert not votes(s, 1)["fresh"] and votes(s, 1)["delayed"]
    assert not votes(s, -1)["both"]
