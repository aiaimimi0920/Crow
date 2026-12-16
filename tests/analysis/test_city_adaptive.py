"""Synthetic-only tests for the adaptive rule and early NBS archive contract."""

import json
from dataclasses import replace
from datetime import date
from hashlib import sha256
from math import expm1
from ssl import SSLCertVerificationError, SSLEOFError
from urllib.error import URLError

import pytest

from scripts.analysis import (
    city_history,
)
from scripts.analysis import (
    city_history_2020 as early,
)
from scripts.analysis import (
    run_city_adaptive as cli,
)
from scripts.analysis.city_adaptive import attenuate, expand, partition, summarize
from scripts.analysis.city_candidates import evaluate
from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin, replay
from src.analysis.six_month import __main__ as analysis_cli
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


def test_constant_flat_mixed_and_noisy_trends():
    flat = attenuate([0] * 6)
    assert flat["effective_weight"] == 0 and set(flat["scenario_pct"].values()) == {0}
    steady = attenuate([-0.01] * 6)
    assert steady["effective_weight"] == 1
    assert steady["scenario_pct"]["adaptive"] == pytest.approx(100 * expm1(-0.06))
    noisy = attenuate([0.01, 0.02, 0.03, 0.04, 0.05, 0.06])
    assert noisy["direction"] == 1
    assert noisy["mad_log"] == pytest.approx(0.015)
    assert noisy["stability"] == pytest.approx(0.7)
    assert noisy["scenario_pct"]["adaptive"] == pytest.approx(
        100 * expm1(6 * 0.035 * 0.7)
    )
    with pytest.raises(ValueError, match="six"):
        attenuate([0.02] * 5)


def test_opposing_net_move_zero_median_and_two_period_guard():
    for tail in (-0.05, -0.08):
        mixed = attenuate([0.01] * 5 + [tail])
        assert mixed["median_log"] > 0 and not mixed["reverse"]
        assert mixed["direction"] == mixed["effective_weight"] == 0
    assert attenuate([0.01, 0.01, 0.08, -0.01, -0.01, -0.01])["effective_weight"] == 0
    guarded = attenuate([-0.02, 0.01, 0.01, 0.01, 0.01, 0.01])
    assert guarded["direction"] == pytest.approx(3 / 7)
    assert guarded["reverse"] and guarded["scenario_pct"]["adaptive"] == 0
    assert guarded["scenario_pct"]["unguarded"] > 0
    neutral = attenuate([-0.01, 0.01, 0.01, 0.01, 0.01, 0.01])
    assert not neutral["reverse"] and neutral["effective_weight"] > 0


def rows():
    result = []
    for i in range(26):
        month = add_months(date(2024, 9, 1), i)
        pub = add_months(month, 1).replace(day=16)
        release = Release(month, pub, dict.fromkeys(TRAIN_CITIES, 100 + i / 10), True)
        result.append(Bulletin(release, pub))
    return result


def base(records, clock="retrieval", as_of=cli.AS_OF):
    return replay(
        records, date(2025, 4, 1), date(2026, 4, 1), as_of, clock=clock, day=12
    )


def test_bridge_and_target_perturbations_do_not_change_weights_or_estimates():
    original = rows()
    initial = expand(original, base(original))[0]
    assert initial["last_observation"] == "2025-02"
    changed = [
        b
        if i < 6
        else replace(
            b, release=replace(b.release, indices=dict.fromkeys(TRAIN_CITIES, 90))
        )
        for i, b in enumerate(original)
    ]
    modified = expand(changed, base(changed))[0]
    for city, old in initial["cities"].items():
        new = modified["cities"][city]
        assert old["observed_pct"] != new["observed_pct"]
        assert old["scenario_pct"] == new["scenario_pct"]
        assert old["effective_weight"] == new["effective_weight"]
    final = expand(original, base(original, as_of=date(2026, 4, 12)))[-1]
    assert final["cities"]["北京"]["errors_pp"] is None
    assert final["cities"]["北京"]["observed_pct"] is None


def test_strict_clock_empty_and_proxy_preserves_exact_comparators():
    backfilled = [
        replace(b, release=replace(b.release, available=cli.AS_OF)) for b in rows()
    ]
    unavailable = summarize(expand(backfilled, base(backfilled)))
    assert unavailable["origin_counts"] == {"no_index_visible": 13}
    assert unavailable["overall"]["adaptive_minus_half_guard_pp"] is None
    b = base(backfilled, "publication_proxy")
    windows = expand(backfilled, b)
    frozen = evaluate(backfilled, b)
    old = {
        key: {"windows": []}
        for key in ("earlier_only", "boundary", "reviewed_with_long_history")
    }
    old["reviewed_with_long_history"]["windows"] = frozen
    cli._check_reviewed(windows, old)
    frozen[0]["cities"]["北京"]["scenario_pct"]["half_guard"] += 0.01
    with pytest.raises(ValueError, match="comparator"):
        cli._check_reviewed(windows, old)
    summary = summarize(windows)
    assert sum(v["n"] for v in summary["nonoverlapping_phases"].values()) == 52
    overall = summary["overall"]
    assert overall["better"] + overall["worse"] + overall["tied"] == 52


def test_separate_intervals_are_disjoint():
    keys = [
        partition(
            {
                "origin": str(add_months(date(2020, 7, 12), i)),
                "target_month": str(add_months(date(2020, 7, 1), i + 6))[:7],
            }
        )
        for i in range(70)
    ]
    assert keys == ["earlier_only"] * 11 + ["boundary"] * 13 + ["reviewed"] * 46


def test_frozen_sources_fail_closed_on_any_replacement(tmp_path, monkeypatch):
    protocol = tmp_path / "protocol.md"
    protocol.write_bytes(b"fixture")
    previous = tmp_path / "previous.json"
    previous.write_bytes(b'{"sources":[]}')
    monkeypatch.setattr(cli, "PROTOCOL", protocol)
    monkeypatch.setattr(cli, "PREVIOUS", previous)
    with pytest.raises(ValueError, match="protocol"):
        cli._inputs(None)
    monkeypatch.setattr(cli, "PROTOCOL_SHA", sha256(protocol.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="unrecognized"):
        cli._inputs(None)
    monkeypatch.setattr(cli, "PREVIOUS_SHA", sha256(previous.read_bytes()).hexdigest())
    monkeypatch.setattr(early, "archive", lambda path: ([], {"a": "changed"}))
    with pytest.raises(ValueError, match="earlier monthly"):
        cli._inputs(tmp_path)


@pytest.mark.parametrize(
    "reason,n",
    [(SSLEOFError("short read"), 2), (SSLCertVerificationError("bad cert"), 1)],
)
def test_retry_only_one_transport_eof(monkeypatch, reason, n):
    calls = []

    def failed(*args):
        calls.append(args)
        raise URLError(reason)

    monkeypatch.setattr(early, "fetch_snapshot", failed)
    with pytest.raises(URLError):
        early._get("2020-01", "test")
    assert len(calls) == n


def test_archive_reuses_valid_months_stops_on_bad_receipt_and_requires_all(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(city_history, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(analysis_cli, "OUTPUT_ROOT", tmp_path)
    calls = []

    def mock(month, url):
        calls.append(month)
        return {
            "observation_month": month,
            "kind": "city_trend_reference_only",
            "source_url": url,
            "snapshot_sha256": sha256(url.encode()).hexdigest(),
            "unit": "previous_month_equals_100",
            "geography": "city_urban_districts_not_counties",
            "community_price_labels": [],
            "market_predictions": [],
            "historical_vintage_verified": False,
            "training_cities_only": True,
            "published_at": str(add_months(date.fromisoformat(month + "-01"), 1))
            + "T09:30:00+08:00",
            "retrieved_at": "2026-12-12T10:00:00+08:00",
            "input_available_at": "2026-12-12T10:00:00+08:00",
            "city_indices": dict.fromkeys(TRAIN_CITIES, 100),
        }

    monkeypatch.setattr(early, "fetch_snapshot", mock)
    with pytest.raises(FileNotFoundError):
        early.archive(tmp_path)
    assert not calls
    snapshots, hashes = early.archive(tmp_path, fetch=True)
    assert len(calls) == len(hashes) == 24
    assert early.archive(tmp_path, fetch=True) == (snapshots, hashes)
    assert len(calls) == 24
    first = early.snapshot_path(tmp_path, "2019-12")
    first.write_text(
        json.dumps({**snapshots[0], "observation_month": "2020-01"}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="invalid city"):
        early.archive(tmp_path, fetch=True)
    assert len(calls) == 24
