from copy import deepcopy
from datetime import date

import pytest

from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_transfer import (
    PRIMARY,
    external,
    forecast,
    local,
    magnitude,
    match,
    replay,
)
from scripts.analysis.city_transfer_metrics import comparison, scale_checks
from scripts.analysis.city_transfer_tables import EXTERNAL, GROUPS
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

ORIGIN = date(2019, 5, 12)
LAST = date(2019, 3, 1)
END = date(2019, 12, 31)


def example():
    sources = []
    for i, value in enumerate([102, 101, 99, 99, 97, 101, 100, 100, 100, 100, 100]):
        month = add_months(LAST, i - 2)
        indices = dict.fromkeys(EXTERNAL, value)
        sources.append(
            {
                "observation_month": str(month)[:7],
                "public_by_day": str(add_months(month, 1).replace(day=18)),
                "input_available_at": "2019-12-29T17:00:00+00:00",
                "city_indices": indices,
                "bands": {b: indices.copy() for b in BANDS},
            }
        )
    return sources


@pytest.mark.parametrize(
    "last,latest,sync,event,expected",
    [
        (100, [99, 99, 101], [1, 1, 1], "added", -1),
        (99, [99, 100, 101], [1, 1, 1], "cancelled", 2),
        (99, [101, 100, 100], [1, -1, -1], "unchanged", -1),
        (99, None, None, "unchanged", -1),
    ],
)
def test_local_pair_can_cancel_or_add_but_keeps_vote(
    last, latest, sync, event, expected
):
    c = local(2, last, 3, latest, sync)
    assert c["event"] == event
    assert c["forecast_pct"]["median"] == expected
    assert c["forecast_pct"]["candidate"] == (-3 if expected < 0 else 3)
    assert c["forecast_sign"]["rescaled"] == c["forecast_sign"]["union"]


def test_no_magnitude_can_introduce_or_erase_a_direction():
    assert magnitude(-3, 1e-12) == -3
    assert magnitude(0, 1) == 0
    assert magnitude(-3, 2) == -2
    c = local(0, 98, 2, [98] * 3, [-1] * 3)
    assert c["forecast_pct"]["candidate"] == 0
    with pytest.raises(ValueError, match="partial"):
        local(1, 100, 2, [99] * 3, None)
    c["forecast_sign"]["rescaled"] = 1
    with pytest.raises(ValueError, match="amplitude"):
        comparison([c])


def test_only_latest_three_and_within_group_confirmation():
    rows = example()
    a, b, c, d = GROUPS["north"]
    for values in rows[2]["bands"].values():
        values[c] = values[d] = 100

    def run():
        return forecast(external(rows, "publication_proxy", END), GROUPS, LAST, ORIGIN)

    first = run()
    assert first["cities"][a]["forecast_sign"]["vote"] == 1
    assert first["cities"][b]["forecast_sign"]["vote"] == 1
    assert first["cities"][GROUPS["inland"][0]]["forecast_sign"]["vote"] == -1
    rows = rows[:3]
    assert run() == first
    for values in rows[2]["bands"].values():
        values[c] = 99
    assert run()["cities"][a]["forecast_sign"]["vote"] == -1


def test_unavailable_size_falls_back_to_pivot_unavailable_market_skips():
    panel = external(example(), "publication_proxy", END)
    month = date(2019, 1, 1)

    def late(cal):
        cal[month] = (date(2019, 5, 13), cal[month][1])

    late(panel[1][BANDS[0]])
    call = forecast(panel, GROUPS, LAST, ORIGIN)
    assert not call["size_ready"]
    for c in call["cities"].values():
        f = c["forecast_pct"]
        assert f["median"] == f["union"] == f["pivot"] < 0
        assert f["vote"] == f["initial"] > 0
    late(panel[0])
    assert forecast(panel, GROUPS, LAST, ORIGIN) is None
    assert not replay(panel, GROUPS, "initial", ORIGIN, 1, END)
    assert len(replay(panel, GROUPS, "revision", ORIGIN, 1, END)) == 1


def test_publication_vs_actual_day_and_label_cutoff():
    cal = external(example(), "publication_proxy", END)
    actual = external(example(), "retrieval", END)
    assert actual[0][LAST][0] == date(2019, 12, 30)
    for stage, issued, last in (
        ("initial", "2019-05-12", "2019-03"),
        ("revision", "2019-05-18", "2019-04"),
    ):
        assert not replay(actual, GROUPS, stage, ORIGIN, 1, END)
        assert not replay(cal, GROUPS, stage, ORIGIN, 1, date(2019, 12, 17))
        (w,) = replay(cal, GROUPS, stage, ORIGIN, 1, date(2019, 12, 18))
        assert (w["issued_on"], w["last_observation"]) == (issued, last)
        assert (w["target_month"], w["label_ready"]) == ("2019-11", "2019-12-18")
        assert all(c["observed_pct"] == 1 for c in w["cities"].values())
    with pytest.raises(ValueError, match="calendar"):
        replay(cal, GROUPS, "initial", ORIGIN.replace(day=11), 1, END)
    cal[0][date(2019, 4, 1)] = (ORIGIN, {})
    with pytest.raises(ValueError, match="latest"):
        replay(cal, GROUPS, "initial", ORIGIN, 1, END)


@pytest.mark.parametrize(
    "change", ["city", "value", "timezone", "month", "duplicate", "day", "band"]
)
def test_reject_malformed_external_rows(change):
    rows = example()
    row = rows[0]
    if change == "city":
        row["city_indices"][TRAIN_CITIES[0]] = 100
    elif change == "value":
        row["bands"][BANDS[1]][EXTERNAL[0]] = 0
    elif change == "timezone":
        row["input_available_at"] = "2019-12-31"
    elif change == "month":
        row["public_by_day"] = "2019-03-01"
    elif change == "duplicate":
        rows.append(row)
    elif change == "day":
        row["input_available_at"] = "2019-12-31T23:59:00-07:00"
    else:
        del row["bands"][BANDS[2]]
    with pytest.raises(ValueError):
        external(rows, "publication_proxy", END)


@pytest.mark.parametrize(
    "key", ["initial", "pivot", "vote", "union", "candidate", "label", "issued_on"]
)
def test_match_protects_every_old_forecast_and_label(key):
    prices, _ = external(example(), "publication_proxy", END)
    panel = (
        {
            m: (day, dict.fromkeys(TRAIN_CITIES, x[EXTERNAL[0]]))
            for m, (day, x) in prices.items()
        },
        {b: {} for b in BANDS},
    )
    rows = replay(panel, PRIMARY, "initial", ORIGIN, 1, END)
    old = deepcopy(rows)
    for c in old[0]["cities"].values():
        for field in ("forecast_pct", "forecast_sign"):
            c[field]["candidate"] = c[field].pop("recency")
    match(rows, old)
    cell = old[0]["cities"][TRAIN_CITIES[-1]]
    if key == "label":
        cell["observed_pct"] += 0.01
    elif key == "issued_on":
        old[0][key] = "2019-05-13"
    else:
        cell["forecast_pct"][key] += 0.01
    with pytest.raises(ValueError):
        match(rows, old)


@pytest.mark.parametrize("n,need", [(4, 3), (12, 8)])
def test_scale_needs_two_thirds_and_both_strict_upper_bounds(n, need):
    def report(delta):
        return {"scales": {"rescaled": {"mae_delta_pp": delta, "n": 1}}}

    cities = {i: report(-1 if i < need else 0) for i in range(n)}
    bounds = {s: {"rescaled_vs_union": {"mae_delta_pp": [-2, -1]}} for s in (12, 24)}
    period = {"overall": report(-1), "by_city": cities, "intervals": bounds}
    panel = {
        stage: {"all": period, "recent": {"overall": report(-1)}}
        for stage in ("initial", "revision")
    }
    assert all(scale_checks(panel, "rescaled").values())
    cities[0] = report(0)
    bounds[24]["rescaled_vs_union"]["mae_delta_pp"][1] = 0
    panel["revision"]["recent"]["overall"] = report(0)
    checks = scale_checks(panel, "rescaled")
    assert not checks["initial_cities"] and not checks["initial_blocks"]
    assert not checks["revision_recent"] and checks["initial_recent"]
