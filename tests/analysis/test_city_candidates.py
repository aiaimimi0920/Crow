"""Synthetic contract checks, with no network or private/production artifacts."""

import json
from dataclasses import replace
from datetime import date
from hashlib import sha256

import pytest

from scripts.analysis import run_city_candidates as cli
from scripts.analysis.city_candidates import evaluate, summarize
from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin, replay
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

FIRST = date(2023, 8, 1)
AS_OF = date(2026, 12, 12)


def records():
    rows = []
    for i in range(34):
        month = add_months(date(2023, 1, 1), i)
        published = add_months(month, 1).replace(day=16)
        rows.append(
            Bulletin(
                Release(month, published, dict.fromkeys(TRAIN_CITIES, 101.0), True),
                published,
            )
        )
    return rows


def update(rows, i, **values):
    b = rows[i]
    rows[i] = replace(
        b, release=replace(b.release, indices={**b.release.indices, **values})
    )


def windows(rows, last=14, clock="retrieval", as_of=AS_OF):
    base = replay(rows, FIRST, add_months(FIRST, last), as_of, clock=clock, day=12)
    return evaluate(rows, base)


def test_damping_is_in_log_space_turn_is_anchored_to_last_visible_month():
    rows = records()
    update(rows, 4, 北京=99, 武汉=100)
    update(rows, 5, 北京=98, 武汉=100)
    update(rows, 6, 北京=180, 武汉=40)
    w = windows(rows, 0)[0]
    assert w["last_observation"] == "2023-06"
    b, wuhan = w["cities"]["北京"], w["cities"]["武汉"]
    assert b["reverse"] and b["recent_two_month_pct"] == pytest.approx(-2.98)
    assert b["scenario_pct"]["guard"] == b["scenario_pct"]["half_guard"] == 0
    assert b["scenario_pct"]["half"] == pytest.approx(100 * (1.01**3 - 1))
    assert b["scenario_pct"]["half"] != pytest.approx(b["scenario_pct"]["drift"] / 2)
    assert not wuhan["reverse"]
    assert wuhan["scenario_pct"]["guard"] == wuhan["scenario_pct"]["drift"]
    assert wuhan["scenario_pct"]["half_guard"] == wuhan["scenario_pct"]["half"]
    metrics = summarize([w])["overall"]
    assert (metrics["guard_triggers"], metrics["guard_worsened"]) == (1, 1)
    assert metrics["city_choice_eligible"] == 0


def test_nonoverlap_maturity_late_intermediate_bulletin_and_inclusive_cutoff():
    rows = records()
    out = windows(rows)
    assert out[13]["choice_origins"] == ["2024-01-12"]
    assert out[14]["choice_origins"] == ["2024-02-12", "2023-08-12"]
    assert out[13]["cities"]["北京"]["choice"] == "insufficient_history_flat"
    assert out[14]["cities"]["北京"]["choice"] == "drift"
    # January 2024 belongs to the first target. The last target month (February)
    # is already published; the intermediate late version still blocks maturity.
    january = rows[12]
    rows[12] = replace(
        january, release=replace(january.release, available=date(2024, 10, 13))
    )
    assert windows(rows)[14]["choice_origins"] == ["2024-02-12"]
    assert (
        windows(rows, clock="publication_proxy")[14]["choice_origins"]
        == out[14]["choice_origins"]
    )
    rows[12] = replace(
        january, release=replace(january.release, available=date(2024, 10, 12))
    )
    assert windows(rows)[14]["choice_origins"] == out[14]["choice_origins"]


def test_choice_city_isolation_ties_and_future_perturbation():
    rows = records()
    for i in range(len(rows)):
        update(rows, i, 武汉=100)
    for i in range(8, 14):
        update(rows, i, 北京=99)
    w = windows(rows)[-1]
    assert w["cities"]["武汉"]["choice"] == "flat"
    assert w["cities"]["北京"]["choice"] == "flat"
    assert w["cities"]["温州"]["choice"] == "drift"
    # Current October origin: even the September release is still unknown.
    for i in range(20, len(rows)):
        update(rows, i, 北京=150, 温州=90)
    revised = windows(rows)[-1]
    for city, c in w["cities"].items():
        assert revised["cities"][city]["choice"] == c["choice"]
        assert revised["cities"][city]["scenario_pct"] == c["scenario_pct"]
    assert (
        revised["cities"]["北京"]["observed_pct"] != w["cities"]["北京"]["observed_pct"]
    )


def test_backfill_has_no_strict_pairs_or_scored_forward_labels():
    rows = [replace(b, release=replace(b.release, available=AS_OF)) for b in records()]
    strict = summarize(windows(rows))
    assert strict["origin_counts"] == {"no_index_visible": 15}
    assert strict["overall"]["mae_pp"]["half_guard"] is None
    proxy = summarize(windows(rows, clock="publication_proxy"))
    assert proxy["overall"]["n"] == 60
    assert proxy["choice_eligible_only"]["n"] == 4
    assert sum(m["n"] for m in proxy["nonoverlapping_phases"].values()) == 60
    early = windows(records(), as_of=date(2024, 10, 12))[-1]
    assert early["status"] == "target_unavailable"
    assert early["cities"]["武汉"]["errors_pp"] is None
    assert early["cities"]["武汉"]["choice"] == "drift"


def test_reproduction_rejects_mismatched_trend_and_unordered_origins():
    rows = records()
    base = replay(rows, FIRST, add_months(FIRST, 1), AS_OF, clock="retrieval", day=12)
    base["windows"].reverse()
    with pytest.raises(ValueError, match="ascending"):
        evaluate(rows, base)
    base["windows"].reverse()
    base["windows"][0]["cities"]["北京"]["drift_pct"] = 0
    with pytest.raises(ValueError, match="reproduce"):
        evaluate(rows, base)


def test_known_and_new_months_never_pool_overlapping_repeats(monkeypatch):
    rows = []
    for i in range(59):
        month = add_months(date(2021, 12, 1), i)
        rows.append(
            {
                "observation_month": str(month)[:7],
                "city_indices": dict.fromkeys(TRAIN_CITIES, 99.5),
                "published_at": str(add_months(month, 1).replace(day=16))
                + "T09:30:00+08:00",
                "input_available_at": "2026-12-12T10:00:00+08:00",
            }
        )

    def simulated(directory):
        months = rows if directory else rows[-26:]
        return months, {"fixture": "ab"}

    monkeypatch.setattr(cli.run_city_rolling.city_history, "load_series", simulated)
    for s in rows:
        s.update(
            source_url="fixture",
            snapshot_sha256="b" * 64,
            retrieved_at=s["input_available_at"],
            historical_vintage_verified=False,
            unit="previous_month_equals_100",
        )
    monkeypatch.setattr(
        cli, "_reviewed", lambda: cli.run_city_rolling.build_report(None, AS_OF)
    )
    with pytest.raises(ValueError, match="receipts changed"):
        cli.build("extension")
    digest = sha256(json.dumps({"fixture": "ab"}).encode()).hexdigest()
    monkeypatch.setattr(cli, "EXTENDED_INPUTS_SHA", digest)
    report = cli.build("extension")
    parts = {
        k: v["publication_proxy"]["day_12"] for k, v in report["comparisons"].items()
    }
    assert {k: v["overall"]["n"] for k, v in parts.items()} == {
        "reviewed": 52,
        "all_extended": 184,
        "earlier_only": 80,
        "boundary": 52,
        "reviewed_with_long_history": 52,
    }
    assert parts["earlier_only"]["windows"][-1]["target_month"] == "2024-08"
    assert parts["reviewed"]["overall"]["city_choice_eligible"] == 0
    assert parts["reviewed_with_long_history"]["overall"]["city_choice_eligible"] == 52
    assert report["forward"]["origin"] == "2026-12-12"
    assert report["forward"]["target_month"] == "2027-06"
    assert report["forward"]["choice_origins"] == []
    assert report["forward"]["cities"]["温州"]["errors_pp"] is None


def test_frozen_report_and_protocol_must_match(tmp_path, monkeypatch):
    old = tmp_path / "old.json"
    old.write_bytes(b"{}")
    monkeypatch.setattr(cli, "ROLLING", old)
    monkeypatch.setattr(cli, "PROTOCOL", old)
    with pytest.raises(ValueError, match="protocol changed"):
        cli.build(None)
    monkeypatch.setattr(cli, "PROTOCOL_SHA", sha256(b"{}").hexdigest())
    with pytest.raises(ValueError, match="receipt changed"):
        cli.build(None)
    monkeypatch.setattr(cli, "ROLLING_SHA", sha256(b"{}").hexdigest())
    monkeypatch.setattr(
        cli.run_city_rolling, "build_report", lambda *_: {"different": True}
    )
    with pytest.raises(ValueError, match="reproduces"):
        cli.build(None)
