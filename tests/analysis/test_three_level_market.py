"""Synthetic cities, transactions and releases only. No live or held-out files."""

import json
from dataclasses import replace
from datetime import date, timedelta

import pytest
from community_mapping_fixtures import mapped_payload

from scripts.analysis import run_three_level_market as cli
from scripts.analysis.auction_price_trend import Pair
from scripts.analysis.city_market import Release, city_path
from scripts.analysis.community_valuation import estimate
from scripts.analysis.district_spread import peer_signals, stable_spread
from scripts.analysis.market_release_2026 import KIND, SOURCES, unpack
from src.analysis.six_month.contracts import TRAIN_CITIES

NOW = date(2026, 12, 12)


def market():
    published = "2026-11-16T09:30:00+08:00"
    observed = "2026-12-11T22:00:00+00:00"
    return {
        "kind": KIND,
        "releases": [
            {
                "observation_month": month,
                "kind": "city_trend_reference_only",
                "source_url": url,
                "snapshot_sha256": "b" * 64,
                "unit": "previous_month_equals_100",
                "geography": "city_urban_districts_not_counties",
                "city_indices": dict.fromkeys(TRAIN_CITIES, 101),
                "training_cities_only": True,
                "historical_vintage_verified": False,
                "published_at": published,
                "retrieved_at": observed,
                "input_available_at": observed,
                "community_price_labels": [],
                "market_predictions": [],
            }
            for month, url in SOURCES.items()
        ],
    }


def test_six_month_drift_separate_from_release_lag_and_beijing_retrieval_date():
    releases = unpack(market())
    assert city_path(releases, "武汉", NOW - timedelta(days=1)) is None
    path = city_path(releases, "武汉", NOW)
    summary = path.summary()
    assert summary["target_month"] == "2027-06"
    assert summary["bridge_months"] == 2
    assert summary["observed_six_month_change_pct"] == pytest.approx(
        (1.01**6 - 1) * 100
    )
    assert summary["last_observation_to_target_scenario_pct"] == pytest.approx(
        (1.01**8 - 1) * 100
    )
    future = Release(
        date(2026, 11, 1), date(2026, 12, 16), dict.fromkeys(TRAIN_CITIES, 200), False
    )
    assert city_path([*reversed(releases), future], "武汉", NOW) == path
    assert city_path(releases, "武汉", date(2027, 1, 1)) is None
    assert city_path(releases[:5] + releases[6:], "武汉", NOW) is None
    with pytest.raises(ValueError, match="duplicate"):
        city_path(releases + [releases[0]], "武汉", NOW)
    with pytest.raises(ValueError, match="training cities"):
        city_path(releases, "上海", NOW)


@pytest.mark.parametrize(
    "bad",
    [
        {"unit": "year_on_year"},
        {"historical_vintage_verified": True},
        {"input_available_at": "2025-01-01"},
        {"source_url": "https://example.com"},
        {"city_indices": dict.fromkeys(TRAIN_CITIES, True)},
        {"city_indices": dict.fromkeys(TRAIN_CITIES, float("nan"))},
    ],
)
def test_bad_public_snapshot_rejected(bad):
    source = market()
    source["releases"][2].update(bad)
    with pytest.raises(ValueError):
        unpack(source)


def test_district_uses_paired_residual_not_difference_of_medians_and_rejects_instability():
    def p(value, ref=0, n=2):
        return Pair("武昌区", value, n, 2, ref)

    # Median of differences = .02, versus .10 - .09 = .01.
    signal = stable_spread([p(0.03, 0), p(0.10, 0.09), p(0.12, 0.10), p(1, n=1)])
    assert signal.value == pytest.approx(0.02)
    assert signal.matched == 4 and signal.repeated == 3
    assert stable_spread([p(0.1), p(0.1), p(0.1, n=1)]).status == "single_item_windows"
    assert stable_spread([p(-0.04), p(0.02), p(0.03)]).status == "unstable_direction"
    assert stable_spread([p(0.01), p(0.01), p(0.5)]).status == "unstable_size"
    with pytest.raises(ValueError, match="matched"):
        stable_spread([p(0, None)])


def test_peer_exclusion_latest_asset_and_late_record_do_not_inflate_evidence():
    rows, releases, origins = cli.demo_inputs()
    end = origins[-1]
    path = city_path(releases, "武汉", end)
    auctions = [r for r in rows if r.kind == "auction"]
    group = auctions[0].group
    observed = peer_signals(auctions, {group}, path)[group]
    assert observed.repeated == 4 and observed.value is not None
    own_changed = [
        replace(r, unit_price=1e7) if r.group == group else r for r in auctions
    ]
    assert peer_signals(own_changed, {group}, path)[group] == observed
    thinned = [
        replace(r, available_at=end + timedelta(days=1))
        if r.community == "合成1"
        else replace(r, property_id="repeat")
        if r.community == "合成2"
        else r
        for r in auctions
    ]
    assert peer_signals(thinned, {group}, path)[group].status == "too_few_pairs"


def test_current_anchor_calibration_and_optional_peer_model_are_separately_gated():
    rows, releases, origins = cli.demo_inputs()
    end = origins[-1]
    output = estimate(rows, releases, origins, end)["武汉"]
    assert output["training_origins"] == 10 and output["training_rows"] == 60
    assert output["insufficient_history"] == 1
    predictions = output["predictions"]
    assert len(predictions) == 6 and all(
        p["target_month"] == "2025-06" for p in predictions
    )
    assert sum(p["district_model_used"] for p in predictions) == 5
    for p in predictions:
        assert (p["without_district_yuan_sqm"] != p["estimated_yuan_sqm"]) == p[
            "district_model_used"
        ]
        assert p["group"][-1] != "合成6"
    no_peers = [r for r in rows if r.kind == "resale"]
    baseline = estimate(no_peers, releases, origins, end)["武汉"]
    assert baseline["district_model"] is None
    assert [r["estimated_yuan_sqm"] for r in baseline["predictions"]] == [
        r["without_district_yuan_sqm"] for r in predictions
    ]
    short = estimate(rows, releases, [end], end)["武汉"]
    assert short["current_anchors"] == 6 and not short["predictions"]
    assert "insufficient_mature_calibration" in short["valuation_blockers"]
    late = [replace(r, available=end) for r in releases if r.available <= end]
    frozen = estimate(rows, late, origins, end)["武汉"]
    assert frozen["city"] and not frozen["predictions"]
    assert "insufficient_historical_index_vintages" in frozen["valuation_blockers"]


def test_future_truth_cannot_change_fit_or_quote_and_constant_city_has_no_anchor_offset():
    rows, releases, origins = cli.demo_inputs()
    end = origins[-1]
    comparable = [replace(r, unit_price=10000.0) for r in rows if r.kind == "resale"]
    flat = [replace(r, indices=dict.fromkeys(TRAIN_CITIES, 100)) for r in releases]
    expected = estimate(comparable, flat, origins, end)
    assert all(
        p["estimated_yuan_sqm"] == pytest.approx(10000)
        for p in expected["武汉"]["predictions"]
    )
    future = [
        replace(
            r,
            record_id="late" + r.record_id,
            property_id="late" + r.property_id,
            unit_price=9e6,
            available_at=end + timedelta(days=1),
        )
        for r in comparable
    ]
    assert estimate(comparable + future, flat, origins, end) == expected
    assert estimate([], flat, origins, end)["武汉"]["predictions"] == []
    with pytest.raises(ValueError, match="mixed"):
        estimate([replace(comparable[0], synthetic=False)], flat, origins, end)
    with pytest.raises(ValueError, match="training cities"):
        estimate([replace(comparable[0], city="上海")], flat, origins, end)


def test_curated_guard_rejects_unused_mapping_before_price_decode(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    source = tmp_path / "curated.json"
    payload = mapped_payload()
    payload["transactions"][0]["unit_price"] = "not-a-price"
    payload["community_mapping"]["entries"].append({"selector": {"city": "上海市"}})
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="mapping outside training"):
        cli._training_input(source)
    payload["community_mapping"]["entries"].pop()
    payload["transactions"][-1]["city"] = "上海市"
    source.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="transaction outside training"):
        cli._training_input(source)


def test_future_snapshots_can_extend_but_not_overwrite_the_frozen_window():
    payload = market()
    extra = dict(
        payload["releases"][-1],
        observation_month="2026-11",
        source_url="https://www.stats.gov.cn/sj/zxfb/202612/t20261216_1234567.html",
        published_at="2026-12-16T09:30:00+08:00",
        retrieved_at="2026-12-17T09:30:00+08:00",
        input_available_at="2026-12-17T09:30:00+08:00",
    )
    extended = unpack(payload, (extra,))
    assert city_path(extended, "武汉", NOW).last == date(2026, 10, 1)
    assert city_path(extended, "武汉", date(2027, 1, 1)).last == date(2026, 11, 1)
    for wrong in (
        dict(extra, observation_month="2026-10"),
        dict(extra, observation_month="2026-12"),
        dict(extra, source_url="https://example.com/202612/t20261216_1234567.html"),
    ):
        with pytest.raises(ValueError):
            unpack(payload, (wrong,))
    with pytest.raises(ValueError):
        unpack(payload, (extra, extra))


def test_closing_one_history_window_below_three_rejects_only_that_community():
    rows, releases, origins = cli.demo_inputs()
    end = origins[-1]
    changed = [
        replace(r, available_at=end + timedelta(days=1))
        if r.kind == "resale"
        and r.community == "合成0"
        and r.traded_at >= date(2024, 10, 1)
        and (r.traded_at.month != 12 or r.traded_at.day == 6)
        else r
        for r in rows
    ]
    result = estimate(changed, releases, origins, end)["武汉"]
    assert result["current_anchors"] == 5 and result["insufficient_history"] == 2
    assert len(result["predictions"]) == 5
    assert all(p["group"][-1] != "合成0" for p in result["predictions"])
