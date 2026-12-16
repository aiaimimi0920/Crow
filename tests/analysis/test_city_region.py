from datetime import date

import pytest

from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_region import (
    PARTITIONS,
    decide,
    eligible,
    original,
    project,
    score,
)
from scripts.analysis.city_region_metrics import geography
from scripts.analysis.city_region_source import NEW
from src.analysis.six_month.contracts import add_months

ORIGIN = date(2020, 3, 12)


def fixture(n=37):
    prices, bands = {}, {b: {} for b in BANDS}
    last = date(2020, 1, 1)
    for i in range(1 - n, 9):
        m = add_months(last, i)
        issued = add_months(m, 1).replace(day=16)
        values = dict.fromkeys(NEW, 99.9)
        values[NEW[0]] = 100.1 if i == 0 else 100.0
        prices[m] = issued, values
        for b in BANDS:
            bands[b][m] = issued, values.copy()
    return prices, bands


def test_partitions_count_unordered_quartets_once():
    assert len(PARTITIONS) == 19
    seen = set()
    for j, (a, b) in enumerate(PARTITIONS):
        assert set(a).isdisjoint(b) and set(a + b) == set(NEW)
        if j:
            assert len(set(a).intersection(NEW[:4])) == 2
        seen.add(frozenset((frozenset(a), frozenset(b))))
    assert len(seen) == 19


@pytest.mark.parametrize(
    ("local", "oppose", "peer", "candidate", "independent"),
    [
        ((1, 0, 1), 2, -1, 2, 2),
        ((1, 0, 0), 2, -1, -1, 2),
        ((-1, 0, -1), 1, 2, 2, -1),
        ((-1, -1, -1), 3, -1, -1, -1),
        (None, 3, -1, 2, 2),
    ],
)
def test_local_majority_is_a_veto_not_a_confirmation(
    local, oppose, peer, candidate, independent
):
    f = decide(2, True, oppose, local)["forecast_pct"]
    assert (f["peer"], f["candidate"], f["local"]) == (peer, candidate, independent)
    assert set(decide(-2, False, oppose, local)["forecast_pct"].values()) == {-2}


def test_pivot_risk_recomputed_for_its_own_sign():
    assert eligible(-0.31, 8, True) and not eligible(0.31, 8, True)
    assert eligible(0.3, 7, True) and not eligible(0.3, None, True)
    assert not eligible(0, -8, True) and not eligible(-0.2, 8, False)


def test_full_history_required_and_no_future_or_late_report_used():
    panel = fixture()
    call = project(panel, ORIGIN, "initial")
    c = call["cities"][NEW[0]]
    assert c["vetoed"] and c["eligible"] and c["opposed"] == 3
    assert "observed_pct" not in c and c["geography"]["candidate"] == [c["pivot"]] * 19
    assert not project(fixture(36), ORIGIN, "initial")["cities"][NEW[0]]["eligible"]
    for cal in (panel[0], *panel[1].values()):
        cal[date(2020, 2, 1)][1][NEW[0]] = 98
        cal[date(2020, 5, 1)][1][NEW[0]] = 107
    assert project(panel, ORIGIN, "initial") == call
    updated = project(panel, ORIGIN, "revision")
    assert (
        updated["visible_through"] == "2020-02" and updated["issued_on"] == "2020-03-16"
    )
    prices = {k: (date(2026, 12, 13), v) for k, (_, v) in panel[0].items()}
    for stage in ("initial", "revision"):
        assert project((prices, panel[1]), ORIGIN, stage) is None


def test_missing_split_disables_only_its_original_group_and_never_fills_100():
    panel = fixture()
    before = project(panel, ORIGIN, "initial")
    panel[1][BANDS[2]][date(2019, 11, 1)][1].pop(NEW[3])
    call = project(panel, ORIGIN, "initial")
    assert call["incomplete_groups"] == ["northeast"]
    for k in NEW[:4]:
        c = call["cities"][k]
        assert c["local_signs"] is None
        assert (
            c["forecast_pct"]["candidate"] == c["forecast_pct"]["union"] == c["pivot"]
        )
    for k in NEW[4:]:
        assert before["cities"][k] == call["cities"][k]
    assert project(panel, ORIGIN, "revision")["incomplete_groups"] == []


def test_scoring_rejects_different_clocks_and_excludes_bridge_months():
    panel = fixture()
    call = project(panel, ORIGIN, "initial")
    expected = {**call, "label_ready": "2020-10-16"}
    panel[0][date(2020, 3, 1)][1][NEW[1]] = 120
    result = score(panel[0], call, expected)
    assert result["cities"][NEW[1]]["observed_pct"] == pytest.approx(
        (0.999**6 - 1) * 100
    )
    expected["label_ready"] = "2020-10-17"
    with pytest.raises(ValueError, match="unpaired"):
        score(panel[0], call, expected)


def test_historical_path_rejects_changed_peer_comparator_and_late_area_data():
    _, bands = fixture()
    c = {"forecast_pct": {"union": 1, "any": 1}, "eligible": True, "votes": {"any": 2}}
    w = {
        "visible_through": "2020-01",
        "issued_on": str(ORIGIN),
        "month_pairs": 36,
        "cities": {NEW[0]: c},
    }
    with pytest.raises(ValueError, match="peer"):
        original(bands, w)
    bands[BANDS[0]][date(2020, 1, 1)] = date(2020, 3, 13), {}
    with pytest.raises(ValueError, match="unreleased"):
        original(bands, w)


def test_geography_averages_splits_not_rows_and_keeps_exact_zero():
    calls = [1.0] + [-1.0] * 9 + [1.0] * 9
    cells = {
        k: {"observed_pct": 1, "geography": {"candidate": calls, "peer": [1.0] * 19}}
        for k in NEW
    }
    rows = [{"origin": str(add_months(ORIGIN, i)), "cities": cells} for i in range(24)]
    g = geography(rows)
    assert g["candidate"]["wins"] == 9 and g["candidate"]["ties"] == 9
    assert g["candidate"]["mixed_mean_hits"] == 96
    for q in g["intervals"].values():
        assert q["candidate"] == {"hit_delta_pp": [50, 50], "mae_delta_pp": [-1, -1]}
        assert q["peer"]["hit_delta_pp"] == [0, 0]
