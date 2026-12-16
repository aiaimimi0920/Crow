from datetime import date

import pytest

from scripts.analysis.city_barometer import BASKET, votes
from scripts.analysis.city_direction import direction
from scripts.analysis.city_size_vote import change
from scripts.analysis.city_stall import START, Risk, decide, forecast, project, slower
from scripts.analysis.city_stall_metrics import attribution, brier
from scripts.analysis.city_timing import decide as baseline
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def fixture(gap):
    cal, ref, rows = {}, {}, []
    for i in range(42):
        m = add_months(START, i)
        release = add_months(m, 1).replace(day=16)
        cal[m] = release, {"北京": 100.1, "武汉": 99.8}
        ref[m] = release, dict.fromkeys(BASKET, 101 if i < 3 else 100.1)
    for i in range(30):
        m = add_months(START, i)
        origin = add_months(m, gap).replace(day=12)
        at = origin if gap == 2 else cal[m][0]
        end = add_months(m, gap + 6)
        basket = votes(ref, m, at)
        cells = {}
        for k in cal[m][1]:
            y = change(cal, end, 6, k)
            cells[k] = dict(
                baseline(1, False, basket, False),
                observed_sign=direction(y),
                observed_pct=y,
            )
        rows.append(
            {
                "origin": str(origin),
                "issued_on": str(at),
                "reference_month": str(m)[:7],
                "target_month": str(end)[:7],
                "label_ready": str(cal[end][0]),
                "basket": basket,
                "cities": cells,
            }
        )
    return cal, ref, rows


@pytest.mark.parametrize("s", [-1, 1])
def test_symmetric_threshold_and_original_coverage(s):
    assert not slower(s, [2 * s, s])
    assert not slower(s, [-s, -s])
    assert slower(s, [s, -s])
    b = {"up": 8 + s, "down": 8 - s}
    old = baseline(s, False, b, False)
    p = [2 * s, s / 2]
    c = decide(old, b, p, p)
    assert c["forecast_pct"]["J"] == -s / 2
    assert c["forecast_pct"]["D"] == s / 2
    assert decide(old, b, p, [s, s])["forecast_pct"]["J"] == s
    for u, risk in [(s, True), (0, None), (-s, False), (-s, True)]:
        other = baseline(u, risk, b, False)
        result = decide(other, b, p, p)
        assert result["flags"] is None
        assert result["forecast_pct"]["J"] == other["forecast_pct"]["A"]
    assert decide(old, {"up": 8, "down": 8}, p, p)["flags"] is None
    old["forecast_pct"]["A"] = 0
    with pytest.raises(ValueError, match="changed"):
        decide(old, b, p, p)


@pytest.mark.parametrize("stage,gap", [("initial", 2), ("revision", 1)])
def test_exact_maturity_and_truncated_future(stage, gap):
    cal, ref, rows = fixture(gap)
    i = 5 + 12 + gap + 6
    m = add_months(START, i)
    calls = forecast(cal, ref, stage, rows)
    assert not calls[4]["market"] and calls[5]["market"]
    assert not calls[i - 1]["cities"]["北京"]["risk"]
    issued = calls[i]
    assert issued["months"] == 12
    assert issued["last_training_target"] == str(add_months(m, -1))[:7]
    bj = issued["cities"]["北京"]
    assert "observed_sign" not in bj and bj["risk"]["pooled"]["B"] == 0.5
    assert bj["risk"]["excluded"]["B"] == pytest.approx(13 / 14)
    assert issued["cities"]["武汉"]["risk"]["excluded"]["B"] == pytest.approx(1 / 14)
    for w in rows[17:]:
        for c in w["cities"].values():
            del c["observed_sign"], c["observed_pct"]
    assert (
        forecast(
            {k: v for k, v in cal.items() if k <= m},
            {k: v for k, v in ref.items() if k <= m},
            stage,
            rows[: i + 1],
        )
        == calls[: i + 1]
    )


def test_prices_clock_overlap_and_missing_vote():
    cal, ref, rows = fixture(2)
    w = rows[5]
    assert project(cal, ref, "initial", w)["cities"]["北京"]["flags"]["M"]
    with pytest.raises(ValueError, match="panel"):
        project(cal, ref, "initial", dict(w, cities={HOLDOUT_CITIES[0]: {}}))
    with pytest.raises(ValueError, match="reference"):
        project(cal, ref, "revision", w)
    day, values = cal[START]
    cal[START] = date(2015, 1, 1), values
    with pytest.raises(ValueError, match="unavailable"):
        project(cal, ref, "initial", w)
    cal[START] = day, values
    del ref[START]
    with pytest.raises(ValueError, match="panel"):
        project(cal, ref, "initial", w)


def test_weight_with_mixed_months_no_opposite_side_pooling():
    def event(alert, truth):
        return {
            "forecast_sign": {"U": 1},
            "observed_sign": truth,
            "flags": {"J": alert, "M": True, "L": alert},
            "market_sign": -1,
        }

    a, b = event(True, -1), event(False, 1)
    row = {"cities": {"北京": a, "武汉": b}, "target_month": "2019-01"}
    risk = Risk()
    for _ in range(12):
        risk.add(row)
    p = risk.estimate("北京", a)
    assert p["pooled"]["P"] == pytest.approx(2 / 3)
    assert p["excluded"]["P"] == pytest.approx(1 / 14)
    opposite = dict(a, forecast_sign={"U": -1})
    assert risk.estimate("北京", opposite)["pooled"]["P"] == 0.5
    split = attribution([row])
    assert split["within_month_error_delta"] == 1
    assert split["groups"]["both"]["market_relative_to_u"]["-1"] == 1


def test_empty_resampled_probability_draws_are_not_dropped():
    rows = [{"origin": str(add_months(START, i)), "cities": {}} for i in range(48)]
    rows[0]["cities"]["北京"] = {
        "forecast_sign": {"U": 1},
        "observed_sign": -1,
        "risk": {"pooled": {"B": 0.5, "P": 0.75}},
    }
    result = brier(rows, "pooled")
    assert result == {
        "n": 1,
        "B": 0.25,
        "P": 0.0625,
        "intervals": {12: None, 24: None},
    }
