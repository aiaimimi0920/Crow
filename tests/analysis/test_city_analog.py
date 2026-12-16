from datetime import date
from itertools import combinations
from math import comb

import pytest

from scripts.analysis.city_analog import combinations_against, decide, project, rank
from scripts.analysis.city_analog_metrics import compare_random, diagnose, expected
from scripts.analysis.city_barometer import BASKET, votes
from scripts.analysis.city_timing import decide as baseline
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

END = date(2021, 7, 1)
AT = date(2021, 9, 12)


def fixture():
    prices, ref = {}, {}
    for lag in range(25):
        m = add_months(END, -lag)
        when = add_months(m, 1).replace(day=16)
        prices[m] = when, {"北京": 100.1, "武汉": 99.9}
        ref[m] = when, {city: 100.1 if i < 5 else 99.9 for i, city in enumerate(BASKET)}
    basket = votes(ref, END, AT)
    w = {
        "origin": str(AT),
        "issued_on": str(AT),
        "reference_month": "2021-07",
        "target_month": "2022-03",
        "basket": basket,
        "cities": {
            k: baseline(u, True, basket, False) for k, u in (("北京", 1), ("武汉", -1))
        },
    }
    return prices, ref, w


def test_select_before_latest_vote_accept_all_ties_and_no_future_required():
    prices, ref, w = fixture()
    before = project(prices, ref, w, "initial")
    bj, wh = before["cities"].values()
    assert before["ready"] and bj["peers"]["K"] == list(range(5))
    assert wh["peers"]["K"] == bj["peers"]["L"] == list(range(5, 16))
    assert bj["opinion"] == {"A": -1, "K": 1, "L": -1, "R": 1}
    assert bj["forecast_pct"]["K"] == 1 and bj["forecast_pct"]["A"] == -0.5
    assert bj["random_total"] == comb(16, 5)
    assert "observed_sign" not in bj
    prices[END][1]["北京"] = 99
    assert project(prices, ref, w, "initial") == before
    for i in range(4):
        a, b = BASKET[i], BASKET[5 + i]
        ref[END][1][a], ref[END][1][b] = ref[END][1][b], ref[END][1][a]
    after = project(prices, ref, w, "initial")["cities"]["北京"]
    assert after["peers"] == bj["peers"] and after["forecast_pct"]["K"] == -0.5


def test_missing_lag_keeps_a_and_full_tie_takes_all_peers():
    prices, ref, w = fixture()
    months = sorted(ref)
    start = months[0]
    ref[start] = date(2021, 9, 13), ref[start][1]
    result = project(prices, ref, w, "initial")
    assert not result["ready"]
    bj = result["cities"]["北京"]
    assert bj["forecast_pct"]["A"] == bj["forecast_pct"]["K"] == -0.5
    assert expected(dict(bj, observed_sign=-1, observed_pct=-1)) == (1, 0.5)
    for m in months[:-1]:
        ref[m] = prices[m][0], dict.fromkeys(BASKET, 100.1)
    assert rank(prices, ref, END, AT, ("北京",))["北京"]["K"] == list(range(16))


def test_reserved_or_overlapping_city_wrong_clock_and_old_decision_rejected():
    prices, ref, w = fixture()
    for k in (BASKET[0], HOLDOUT_CITIES[0]):
        with pytest.raises(ValueError, match="reserved"):
            rank(prices, ref, END, AT, (k,))
    with pytest.raises(ValueError, match="calendar"):
        project(prices, ref, w, "revision")
    w["cities"]["北京"]["forecast_pct"]["F"] = 1
    with pytest.raises(ValueError, match="decision"):
        project(prices, ref, w, "initial")


@pytest.mark.parametrize(
    "against,same,size", [(4, 4, 4), (2, 0, 9), (0, 0, 16), (10, 5, 8), (3, 12, 5)]
)
def test_random_expectation_matches_all_subsets_and_ignores_flats(against, same, size):
    sides = [-1] * against + [1] * same + [0] * (16 - against - same)
    count = sum(sum(t) < 0 for t in combinations(sides, size))
    assert combinations_against(against, same, size) == (count, comb(16, size))


def test_no_extra_flips_on_nonrisk_rows_or_when_peer_vote_ties():
    sides = [1, -1] * 8
    groups = {k: list(range(4)) for k in "KLR"}
    basket = {"up": 8, "down": 8, "flat": 0}
    for risk in (False, True):
        prior = baseline(1, risk, basket, False)
        cell = decide(prior, basket, sides, groups)
        assert not cell["opinion"]["K"] and cell["forecast_pct"]["K"] == 1
        assert bool(cell["random_flips"]) == risk


def test_control_averages_losses_not_price_and_diagnostics_do_not_filter_rows():
    prices, ref, w = fixture()
    cells = project(prices, ref, w, "initial")["cities"]
    rows = []
    for c in cells.values():
        c.update(observed_sign=1, observed_pct=0.1, local_sign=-1)
    q = cells["北京"]
    p = q["random_flips"] / q["random_total"]
    assert 0 < p < 1
    assert expected(q) == pytest.approx((1 - p, 0.6 * p + 0.9 * (1 - p)))
    for i in range(24):
        rows.append(
            {
                "origin": str(add_months(AT, i)),
                "market_sign": i % 3 - 1,
                "cities": cells,
            }
        )
    d = diagnose(rows)
    assert d["n"] == 48 and d["by_alignment"]["opposite"]["n"] == 16
    assert d["raw"]["A"]["current"] == 48 and d["raw"]["K"]["future"] == 24
    control = compare_random(rows, list(cells.values()) * 24)
    assert control["hits"] == pytest.approx(
        24 * sum(expected(c)[0] for c in cells.values())
    )
    gain = (24 - control["hits"]) * 100 / 48
    for delta in control["intervals"].values():
        assert delta["hit_delta_pp"] == pytest.approx([gain, gain])
