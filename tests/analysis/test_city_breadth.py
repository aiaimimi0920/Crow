"""Synthetic tests: no backdating a new bulletin, and the same target across vintages."""

from copy import deepcopy
from dataclasses import replace
from datetime import date

import pytest

from scripts.analysis.city_breadth import (
    breadth_panel,
    forecasts,
    majority,
    update_panel,
)
from scripts.analysis.city_breadth_metrics import selection, summarize
from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

DAY = date(2024, 7, 12)
AS_OF = date(2025, 6, 12)


def source():
    rows = []
    for i in range(14):
        month = add_months(date(2024, 1, 1), i)
        release = add_months(month, 1).replace(day=16)
        index = 97 if i == 5 else 100.5
        rows.append(
            Bulletin(
                Release(month, release, dict.fromkeys(TRAIN_CITIES, index), True),
                release,
            )
        )
    return rows


@pytest.mark.parametrize(
    ("base", "data", "expected"),
    [
        (1, [-2, -1, 1], -1),
        (-2, [1, 3, -1], 1),
        (2, [0, -1, 1], 2),
        (0, [-1, -1, -1], 0),
        (-2, [1e-10, 1, 0], -2),
    ],
)
def test_strict_opposition_and_flat(base, data, expected):
    assert majority(base, data) == expected
    with pytest.raises(ValueError):
        majority(base, data[:2])


def test_later_release_is_not_in_initial_or_target():
    rows = source()
    w = update_panel(rows, [DAY], AS_OF, "retrieval")[0]
    assert w["wait_days"] == 4 and w["revised_on"] == "2024-07-16"
    assert w["revision"] == w["month_end"]
    assert w["initial"]["温州"] == pytest.approx(100 * (1.005**3 - 1))
    assert w["revision"]["温州"] == pytest.approx(100 * (1.005**2 * 0.97 - 1))
    assert w["target_month"] == "2025-01"
    assert w["cities"]["北京"]["observed_pct"] == pytest.approx(100 * (1.005**6 - 1))
    changed = deepcopy(rows)
    changed[5].release.indices["温州"] = 106
    changed[7].release.indices["温州"] = 90
    z = update_panel(changed, [DAY], AS_OF, "retrieval")[0]
    assert z["initial"] == w["initial"] and z["revision"] != w["revision"]
    assert z["cities"]["温州"]["observed_pct"] != w["cities"]["温州"]["observed_pct"]


def test_open_month_cannot_imply_a_future_revision_or_observed_truth():
    rows = source()
    f = forecasts(rows, DAY, DAY, "retrieval")
    assert f["revision"] is f["revised_on"] is f["month_end"] is None
    assert "observed_pct" not in f
    with pytest.raises(ValueError, match="open month"):
        update_panel(rows, [DAY], DAY, "retrieval")
    with pytest.raises(ValueError, match="unavailable outcome"):
        update_panel(rows, [DAY], date(2024, 12, 1), "retrieval")


def test_late_retrieval_cannot_be_substituted_by_publication_or_cross_month_wait():
    rows = source()
    b = rows[5]
    rows[5] = replace(b, release=replace(b.release, available=date(2024, 8, 1)))
    f = forecasts(rows, DAY, AS_OF, "retrieval")
    assert not f["revision"] and f["month_end"] == f["initial"]
    assert forecasts(rows, DAY, AS_OF, "publication_proxy")["wait_days"] == 4
    unseen = [replace(b, release=replace(b.release, available=AS_OF)) for b in rows]
    assert forecasts(unseen, DAY, AS_OF, "retrieval") is None
    assert (
        summarize(update_panel(unseen, [DAY], AS_OF, "retrieval"))["overall"][
            "candidate"
        ]["hit_rate"]
        is None
    )


def test_already_visible_is_not_a_post_origin_revision():
    rows = source()
    rows[5] = Bulletin(replace(rows[5].release, available=DAY), DAY)
    f = forecasts(rows, DAY, AS_OF, "retrieval")
    assert f["last_observation"] == "2024-06" and f["revision"] is None


def test_require_matching_size_calendars_and_paired_metrics():
    rows = source()
    w = update_panel(rows, [DAY], AS_OF, "retrieval")
    sizes = {k: deepcopy(w) for k in BANDS}
    for k in BANDS[:2]:
        sizes[k][0]["initial"]["武汉"] = -1
    panel = breadth_panel(w, sizes, "initial")
    assert breadth_panel(w, sizes, "month_end")[0]["origin"] == "2024-07-31"
    out = summarize(panel, intervals=False)
    assert out["overall"]["reversals"]["lost"] == 1
    assert out["overall"]["initial"]["hits"] == 4
    assert out["overall"]["candidate"]["hits"] == 3
    assert out["overall"]["candidate"]["directional_n"] == 4
    sizes[BANDS[1]][0]["revised_on"] = "2024-07-17"
    with pytest.raises(ValueError, match="unmatched"):
        breadth_panel(w, sizes, "initial")
    empty = summarize([])
    sel = selection(
        {"all": empty, "reviewed": empty}, {"initial": empty, "month_end": empty}, {}
    )
    assert not sel["retain_separate_update"] and not sel["breadth_for_validation"]
