from datetime import date

import pytest

from scripts.analysis.city_size_vote import change, reconstruct
from scripts.analysis.city_wuhan_demand import (
    CITY,
    forecast,
    releases,
    replay,
    signal,
    tenths,
)
from scripts.analysis.city_wuhan_metrics import decision, evaluate, recoveries
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

AT = date(2024, 6, 12)
AS_OF = date(2025, 1, 25)
LAST = date(2024, 5, 1)
PRICE = date(2024, 4, 1)


def sources():
    rows = []
    for i in range(16):
        month = add_months(LAST, -i)
        day = add_months(month, 1).replace(day=9)
        rows.append(
            {
                "observation_month": str(month)[:7],
                "published_at": f"{day}T08:13:00+08:00",
                "input_available_at": f"{AS_OF}T09:00:00+08:00",
                "districts": 15,
                "usable": True,
                "units": 100 - i,
                "area_hundredths_m2": 1_000_000 - i,
            }
        )
    return rows


def volume(rows=None):
    return releases(sources() if rows is None else rows, "publication_proxy", AS_OF)


def test_six_exact_months_and_strict_time():
    d = signal(volume(), AT, PRICE)
    assert d["months"] == [
        "2024-05",
        "2024-04",
        "2024-03",
        "2023-05",
        "2023-04",
        "2023-03",
    ]
    assert d["newer"] and d["growing"] and d["recent"]["units"] == 297
    assert d["prior_year"]["units"] == 261
    strict = releases(sources(), "retrieval", AS_OF)
    assert signal(strict, AT, PRICE) == {"state": "not_yet_visible"}
    assert signal(strict, AS_OF, PRICE)["state"] == "stale"


@pytest.mark.parametrize("key", ["units", "area_hundredths_m2"])
def test_both_measures_must_increase_strictly(key):
    rows = sources()
    rows[0][key] -= 36
    assert not signal(volume(rows), AT, PRICE)["growing"]


def test_future_release_cannot_affect_last_seen_or_mask_a_dispute():
    rows = sources()
    rows[0]["published_at"] = "2024-06-12T16:01:00+00:00"
    d = signal(volume(rows), AT, PRICE)
    assert d["last_observation"] == "2024-04" and not d["newer"]
    rows[0]["usable"] = False
    rows[0]["units"] = 1_000_000
    assert signal(volume(rows), AT, PRICE) == d
    assert signal(volume(rows), AT.replace(day=13), PRICE)["state"] == "disputed"


@pytest.mark.parametrize("i", [0, 1, 2, 12, 13, 14])
def test_reject_disputes_in_any_used_month_only(i):
    rows = sources()
    rows[8]["usable"] = False
    assert signal(volume(rows), AT, PRICE)["state"] == "ready"
    rows[i]["usable"] = False
    assert signal(volume(rows), AT, PRICE)["state"] == "disputed"


def test_span_requires_visible_intermediate_months_and_constant_districts():
    rows = sources()
    rows[9]["districts"] = 16
    assert signal(volume(rows), AT, PRICE)["state"] == "boundary_change"
    rows[9]["published_at"] = "2024-06-19T13:00:00+08:00"
    assert signal(volume(rows), AT, PRICE)["state"] == "incomplete_span"
    rows.pop(9)
    assert signal(volume(rows), AT, PRICE)["state"] == "incomplete_span"


@pytest.mark.parametrize(
    "stamp",
    [
        "2024-06-08T11:00:00+08:00",
        "2024-06-09T08:12:59+08:00",
        "2025-01-26T01:00:00+08:00",
        "2024-06-12",
    ],
)
def test_invalid_availability(stamp):
    rows = sources()
    rows[0]["input_available_at"] = stamp
    with pytest.raises(ValueError, match="release"):
        volume(rows)


def test_ties_and_recovery_controls():
    d = {"state": "ready", "growing": True}
    assert forecast(-2, [998, 999, 997], d) == {
        "price_only": -2,
        "volume_only": 1,
        "candidate": -2,
    }
    assert forecast(-2, [999, 999, 997], {"state": "stale"}) == {
        "price_only": 1,
        "volume_only": -2,
        "candidate": -2,
    }
    for a in (0, 1):
        assert forecast(a, [999, 999, 997], d)["candidate"] == a
    with pytest.raises(ValueError, match="tenths"):
        tenths(99.95)


def panel(stage="initial"):
    cal = {}
    for i in range(-3, 8):
        m = add_months(LAST, i)
        price = {-3: 99.6, -2: 99.6, -1: 99.9, 0: 99.0, 1: 93.0}.get(i, 100.1)
        cal[m] = (add_months(m, 1).replace(day=17), dict.fromkeys(TRAIN_CITIES, price))
    end = PRICE if stage == "initial" else LAST
    at = AT if stage == "initial" else cal[end][0]
    ref = reconstruct(cal, end, at)
    w = {
        "origin": str(AT),
        "issued_on": str(at),
        "last_observation": str(end)[:7],
        "target_month": "2024-12",
        "cities": {
            k: {
                "forecast_pct": ref[k],
                "observed_pct": change(cal, date(2024, 12, 1), 6, k),
                "observed_sign": 1,
            }
            for k in TRAIN_CITIES
        },
    }
    return cal, w


def test_local_only_update_is_separate_and_bridge_is_not_a_label():
    rows = []
    for stage in ("initial", "revision"):
        cal, w = panel(stage)
        r = replay(cal, volume(), w, stage, AS_OF)
        assert 0.6 < r["cities"][CITY]["observed_pct"] < 0.61
        assert {
            k for k, c in r["cities"].items() if c["forecast_sign"]["candidate"] > 0
        } == ({CITY} if stage == "initial" else set())
        rows.append(r)
    x = recoveries(rows)
    assert x["confirmed"]["n"] == x["other"]["n"] == 1
    assert x["ready"]["up"] == 2 and x["newer"]["n"] == 1


def test_unscored_has_no_truth_and_no_access_to_tomorrow():
    cal, w = panel()
    with pytest.raises(ValueError, match="outcome"):
        replay(cal, volume(), w, "forward", AT)
    for c in w["cities"].values():
        del c["observed_pct"], c["observed_sign"]
    trimmed = {m: v for m, v in cal.items() if m <= PRICE}
    now = replay(trimmed, volume(), w, "forward", AT)
    assert now == replay(cal, volume(), w, "forward", AT)
    assert "observed_pct" not in now["cities"][CITY]


def test_fail_closed_on_calendar_or_outcome_drift():
    cal, w = panel()
    with pytest.raises(ValueError, match="calendar"):
        replay(cal, volume(), w, "revision", AS_OF)
    with pytest.raises(ValueError, match="unavailable resale"):
        replay(cal, volume(), w, "initial", date(2024, 12, 31))
    w["cities"][CITY]["observed_pct"] = -0.5
    with pytest.raises(ValueError, match="target mismatch"):
        replay(cal, volume(), w, "initial", AS_OF)
    cal[PRICE] = (AS_OF, cal[PRICE][1])
    with pytest.raises(ValueError, match="calendar"):
        replay(cal, volume(), w, "initial", AS_OF)


def test_no_comparable_cases_does_not_pass():
    empty = evaluate([], aggregate=True)
    assert empty["all"]["recoveries"]["confirmed"]["up_rate"] is None
    result = decision({"aggregate": {"initial": empty, "revision": empty}, "sizes": {}})
    assert not any(result["checks"].values())
