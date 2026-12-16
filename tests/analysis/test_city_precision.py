"""Synthetic-only paired timing, precision warnings and no-lookahead tests."""

from copy import deepcopy
from dataclasses import replace
from datetime import date

import pytest

from scripts.analysis.city_breadth import update_panel
from scripts.analysis.city_market import Release
from scripts.analysis.city_precision import (
    attach,
    bounds,
    calls,
    forward,
    signal,
    stable,
)
from scripts.analysis.city_precision_metrics import evaluate, risk, selection
from scripts.analysis.city_rolling import Bulletin
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

DAY = date(2021, 9, 12)
AS_OF = date(2022, 12, 12)


def source():
    rows = []
    for i in range(18):
        month = add_months(date(2021, 1, 1), i)
        pub = add_months(month, 1).replace(day=16)
        index = 98 if i == 7 else 100.4
        rows.append(
            Bulletin(Release(month, pub, dict.fromkeys(TRAIN_CITIES, index), True), pub)
        )
    return rows


def test_granularity_can_change_sign_even_when_product_is_negative():
    data = [100, 100.1, 99.9]
    lo, hi = bounds(data)
    assert lo == pytest.approx(100 * (0.9995 * 1.0005 * 0.9985 - 1))
    assert lo < 0 < hi and stable(data) == 0
    assert stable([99.9, 99.9]) == -1
    assert stable([100.1, 100.1]) == 1
    assert stable([100.05]) == 0


def test_reversal_requires_three_stable_votes_and_strict_majority():
    s = signal([100, 100.1, 99.9, 101, 101, 101])
    assert s["warning"] == "tick_sensitive"
    assert s["flip"] and s["forecast_pct"]["candidate"] == pytest.approx(0.0001)
    assert s["forecast_sign"]["initial"] == -1
    tied = signal([101, 100, 99, 99, 100, 101])
    assert tied["warning"] == "tick_sensitive" and not tied["flip"]
    weak = signal([100, 100.1, 99.9, 100, 100, 101])
    assert not weak["flip"]
    flat = signal([100, 100, 100, 101, 101, 101])
    assert not flat["flip"] and flat["forecast_sign"]["candidate"] == 0


def test_significant_two_month_divergence_warns_but_does_not_override():
    s = signal([99.8, 99.9, 101, 99, 99, 99])
    assert s["warning"] == "divergent" and s["forecast_sign"]["candidate"] == 1
    assert s["forecast_pct"]["initial"] == s["forecast_pct"]["candidate"]
    assert signal([101] * 6)["warning"] is None
    with pytest.raises(ValueError, match="six"):
        signal([101] * 5)


def test_current_and_revised_only_see_inputs_as_of_each_clock():
    rows = source()
    changed = deepcopy(rows)
    for row in changed[7:]:
        row.release.indices["武汉"] = 106
    a, b = [forward(s, DAY) for s in (rows, changed)]
    assert a == b and a["revision"] is None and a["accuracy"] is None
    assert a["last_observation"] == "2021-07"
    assert all("observed_pct" not in c for c in a["cities"].values())
    updated = calls(rows, DAY.replace(day=16), "retrieval")
    assert updated["last_observation"] == "2021-08"
    assert updated["cities"]["武汉"] != a["cities"]["武汉"]
    b = rows[7]
    rows[7] = replace(b, release=replace(b.release, available=date(2021, 10, 1)))
    assert calls(rows, DAY.replace(day=16), "retrieval")["cities"] == a["cities"]
    assert calls(rows, DAY.replace(day=16), "publication_proxy") == updated


def test_missing_old_month_not_hidden_by_complete_three_month_window():
    rows = source()
    with pytest.raises(ValueError, match="no index visible"):
        calls(rows, date(2021, 1, 12), "retrieval")
    delayed = replace(rows[2].release, available=AS_OF)
    rows[2] = replace(rows[2], release=delayed)
    with pytest.raises(ValueError, match="incomplete"):
        calls(rows, DAY, "retrieval")
    with pytest.raises(ValueError, match="clock"):
        calls(rows, DAY, "wrong")


def test_update_reconciles_origin_target_and_frozen_controls():
    rows = source()
    ws = update_panel(rows, [DAY], AS_OF, "retrieval")
    first = attach(rows, ws, "initial", "retrieval")
    revised = attach(rows, ws, "revision", "retrieval")
    assert first[0]["origin"] == "2021-09-12" and revised[0]["origin"] == "2021-09-16"
    assert revised[0]["target_month"] == first[0]["target_month"] == "2022-03"
    broken = deepcopy(first)
    broken[0]["cities"]["北京"]["forecast_pct"]["half_guard"] += 1
    with pytest.raises(ValueError, match="guarded"):
        attach(rows, ws, "initial", "retrieval", broken)
    with pytest.raises(ValueError, match="calendar"):
        attach(rows, ws, "revision", "retrieval", first)
    changed = deepcopy(ws)
    changed[0]["cities"]["北京"]["observed_pct"] = -7
    z = attach(rows, changed, "initial", "retrieval")
    assert z[0]["cities"]["北京"]["observed_pct"] == -7
    assert (
        z[0]["cities"]["北京"]["forecast_pct"]
        == first[0]["cities"]["北京"]["forecast_pct"]
    )


def test_warning_hit_loss_and_exhaustive_denominators():
    rows = []
    for reason, actual in [
        ("tick_sensitive", 1),
        ("divergent", -1),
        (None, 1),
        (None, -1),
        (None, 1),
    ]:
        c = signal([101] * 6)
        c.update(warning=reason, observed_pct=actual, observed_sign=actual)
        rows.append(c)
    out = risk(rows)
    assert out["warned"] == 2 and out["detected_errors"] == 1
    assert out["false_alarms"] == out["missed_errors"] == 1
    assert out["higher_risk"] and out["error_recall"] == 0.5
    assert not risk(rows[:2])["higher_risk"] and risk([])["error_recall"] is None
    assert risk([rows[0]])["quiet_error_rate"] is None
    empty = evaluate([])
    sel = selection({"initial": empty, "revision": empty}, {})
    assert not any(
        sel[k] for k in ("retain_warning", "flip_for_validation", "revision_transfer")
    )
