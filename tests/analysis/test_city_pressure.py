from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

import pytest

from scripts.analysis.city_barometer import BASKET, votes
from scripts.analysis.city_crosscheck import Reports
from scripts.analysis.city_equity_source import Quotes
from scripts.analysis.city_pressure import Odds, apply, evidence, quarter, timeline
from scripts.analysis.city_pressure_metrics import alerts, brier
from scripts.analysis.city_stall import START
from src.analysis.six_month.contracts import add_months


def quotes(start, n):
    days = tuple(start + timedelta(days=i) for i in range(n))
    pairs = {d: (Decimal(100 + i), Decimal(100)) for i, d in enumerate(days)}
    return Quotes(days, pairs, {}, date(2026, 12, 13))


def test_quarter_needs_64_closes_and_conflicting_endpoints_must_agree():
    q = quotes(START, 65)
    assert quarter(q, q.dates[63]) is None
    q.daily[q.dates[64]] = Decimal(1), Decimal(100)
    assert quarter(q, q.dates[64]) == {
        "start": str(START),
        "stop": str(q.dates[63]),
        "side": 1,
    }
    q.monthly[q.dates[63]] = q.daily[q.dates[64]]
    with pytest.raises(ValueError, match="ambiguous"):
        quarter(q, q.dates[64])


@pytest.mark.parametrize(
    "delta,expected", [((-2, -2), -1), ((2, 1), 0), ((2, -3), 0), ((2, 2), 1)]
)
def test_latest_sales_before_issue_and_dual_robust_signs(delta, expected):
    def item(a, b):
        return {"residential_yoy_tenths": a, "mortgage_yoy_tenths": b}

    at = date(2021, 9, 12)
    jul = date(2021, 7, 1)
    sales = {
        date(2021, 6, 1): (date(2021, 7, 16), item(0, 0)),
        jul: (date(2021, 8, 16), item(*delta)),
        date(2021, 8, 1): (at, item(500, 500)),
    }
    q = quotes(date(2021, 6, 1), 120)
    anchor = date(2021, 7, 31)
    q.monthly[anchor] = q.daily[anchor]
    reports = Reports({jul: (anchor, {})}, {jul: (anchor, 0, 2)}, q)
    out = evidence(reports, sales, at, "2021-07")
    assert out["sides"] == {"S": expected, "P": 0, "E": 1}
    assert out["sales"]["latest"] == "2021-07"
    assert out["quarter"]["stop"] == "2021-09-11"


def test_class_conditioning_ties_and_missing_votes_are_not_negative_evidence():
    odds = Odds()
    votes0 = {"P": 0, "E": 0, "S": 0}
    call = {
        "issued_on": "2015-03-12",
        "target_month": "2015-09",
        "side": 1,
        "evidence": {"sides": dict(votes0, S=1)},
    }
    outcome = {"label_ready": "2015-10-15", "observed_sign": 1}
    with pytest.raises(ValueError, match="unreleased"):
        odds.add(call, outcome, "2015-10-14")
    for i in range(36):
        y = 1 if i < 18 else -1
        odds.add(dict(call, side=y), outcome, "2015-11-12")
    odds.add(call, dict(outcome, observed_sign=0), "2015-11-12")
    assert odds.counts.total() == 36
    assert set(odds.estimate(1, votes0).values()) == {"1/2"}
    assert odds.estimate(1, dict(votes0, S=-1))["N"] == "19/20"
    assert odds.estimate(-1, dict(votes0, S=-1))["N"] == "1/20"
    assert odds.estimate(-1, dict(votes0, S=-1))["X"] == "1/2"
    assert odds.estimate(0, votes0) is None


@pytest.mark.parametrize("stage,gap", [("initial", 2), ("revision", 1)])
def test_no_bridge_or_unpublished_labels_in_fit(monkeypatch, stage, gap):
    monkeypatch.setattr(
        "scripts.analysis.city_pressure.evidence",
        lambda *_: {"sides": {"P": 1, "E": -1, "S": -1}},
    )
    ref, windows = {}, []
    end = 5 + gap + 6 + 36
    for i in range(end + 1):
        m = add_months(START, i)
        release = add_months(m, 1).replace(day=16)
        ref[m] = release, dict.fromkeys(BASKET, 101.0)
        origin = add_months(m, gap).replace(day=12)
        at = origin if gap == 2 else release
        windows.append(
            {
                "origin": str(origin),
                "issued_on": str(at),
                "reference_month": str(m)[:7],
                "target_month": str(add_months(m, gap + 6))[:7],
                "basket": votes(ref, m, at),
            }
        )
    calls = timeline(ref, stage, windows, None, {})
    assert calls[-2]["probabilities"] is None
    assert calls[-2]["flips"]["R"] and not calls[-2]["flips"]["T"]
    assert calls[-1]["training"] == {
        "months": 36,
        "turns": 0,
        "last_target": str(add_months(m, -1))[:7],
    }
    assert Fraction(calls[-1]["probabilities"]["B"]) == Fraction(1, 38)
    assert "observed_sign" not in calls[-1]
    ref[m] = release, dict.fromkeys(BASKET, 99.0)
    windows[-1]["basket"] = votes(ref, m, at)
    assert (
        timeline(ref, stage, windows, None, {})[-1]["training"] == calls[-1]["training"]
    )


def test_keep_other_calls_and_count_only_first_alert_in_a_run():
    history, rows = {}, []
    for i in range(3):
        dates = {
            "origin": str(add_months(START, i)),
            "issued_on": "x",
            "reference_month": "y",
            "target_month": "z",
        }
        call = {**dates, "side": 1, "flips": {"N": True}}
        a = {"flags": {}, "forecast_pct": {"U": 1, "A": 1, "F": 1}}
        b = {"flags": None, "forecast_pct": {"U": 1, "A": -0.5, "F": 1}}
        row = apply(call, {**dates, "cities": {"北京": a, "武汉": b}}, history)
        assert not row["cities"]["武汉"]["eligible"]
        assert row["cities"]["武汉"]["forecast_pct"]["N"] == -0.5
        row["cities"]["北京"].update(observed_pct=-1, observed_sign=-1)
        rows.append(row)
    result = alerts(rows, "N")
    assert (result["total"]["gained"], result["starts"]["gained"]) == (3, 1)
    with pytest.raises(ValueError, match="reserved"):
        apply(call, {**dates, "cities": {BASKET[0]: a}}, history)


def test_market_tie_excluded_but_local_flat_is_a_miss():
    calls = [
        {
            "origin": str(add_months(START, i)),
            "side": 1,
            "probabilities": {"B": "1/2", "N": "3/4"},
            "observed_sign": 0,
        }
        for i in range(48)
    ]
    assert not brier(calls)["n"]
    stats = brier(
        calls,
        [{"cities": {"北京": {"eligible": True, "observed_sign": 0}}}] * len(calls),
    )
    assert stats["n"] == 48
    assert stats["intervals"][12] == [-0.1875, -0.1875]
