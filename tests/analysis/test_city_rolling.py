"""Synthetic monthly bulletin fixtures only; neither network nor live evidence."""

import json
from dataclasses import replace
from datetime import date
from hashlib import sha256
from io import BytesIO
from math import prod

import pytest

from scripts.analysis import city_history, market_release_2026, run_city_rolling
from scripts.analysis.city_market import Release, city_path
from scripts.analysis.city_rolling import Bulletin, replay
from src.analysis.six_month import __main__ as analysis_cli
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

ORIGIN = date(2025, 8, 1)
END = date(2026, 12, 12)


def series():
    # July is not published on Aug 12; neither July nor August is a target.
    values = [97, 98, 99, 101, 102, 103, 180, 160, 101, 99, 100, 102, 101, 105]
    rows = []
    for i, index in enumerate(values):
        month = add_months(date(2025, 1, 1), i)
        published = add_months(month, 1).replace(day=16)
        rows.append(
            Bulletin(
                Release(month, published, dict.fromkeys(TRAIN_CITIES, index), True),
                published,
            )
        )
    return rows


def compare(rows, *, clock="retrieval", day=12, as_of=END):
    return replay(rows, ORIGIN, ORIGIN, as_of, clock=clock, day=day)


def test_lag_bridge_excluded_exact_six_month_target_and_current_method_parity():
    rows = series()
    report = compare(rows[::-1])
    assert report["evidence"] == "synthetic_pipeline_test_only"
    w = report["windows"][0]
    assert (w["last_observation"], w["target_month"]) == ("2025-06", "2026-02")
    c = w["cities"]["北京"]
    assert c["drift_pct"] == pytest.approx(100 * ((0.99 * 1.01) ** 3 - 1))
    assert c["observed_pct"] == pytest.approx(
        100 * (prod([1.01, 0.99, 1, 1.02, 1.01, 1.05]) - 1)
    )
    path = city_path([b.release for b in rows], "北京", ORIGIN.replace(day=12))
    assert c["drift_pct"] == pytest.approx(
        path.summary()["median_drift_six_month_scenario_pct"]
    )
    assert report["by_target_chain"]["includes_2026_01"]["n"] == 4
    assert compare(rows, day=None)["windows"][0]["last_observation"] == "2025-07"
    late = compare(rows, as_of=date(2026, 3, 15))
    assert late["origin_counts"] == {"target_unavailable": 1}
    assert late["overall"]["flat_mae_pp"] is None
    assert late["windows"][0]["cities"]["北京"] == {
        "flat_pct": 0.0,
        "drift_pct": c["drift_pct"],
        "observed_pct": None,
    }


def test_proxy_does_not_change_download_stamp_and_origin_day_is_inclusive():
    rows = series()
    backfill = [replace(b, release=replace(b.release, available=END)) for b in rows]
    assert compare(backfill)["origin_counts"] == {"no_index_visible": 1}
    assert (
        compare(backfill, clock="publication_proxy")["windows"]
        == compare(rows)["windows"]
    )
    assert all(b.release.available == END for b in backfill)
    day = ORIGIN.replace(day=12)
    rows[6] = Bulletin(replace(rows[6].release, available=day), day)
    assert compare(rows)["paired_lag_months"] == {"1": 1}
    rows[6] = replace(
        rows[6], release=replace(rows[6].release, available=day.replace(day=13))
    )
    assert compare(rows)["paired_lag_months"] == {"2": 1}
    assert compare(rows, clock="publication_proxy")["paired_lag_months"] == {"1": 1}


def test_gaps_duplicates_mixed_provenance_and_schedule_rejected():
    rows = series()
    assert compare(rows[:2] + rows[3:])["origin_counts"] == {"incomplete_history": 1}
    assert compare(rows[:5] + rows[6:])["origin_counts"] == {"stale_index": 1}
    assert compare(rows[:9] + rows[10:])["origin_counts"] == {"target_unavailable": 1}
    with pytest.raises(ValueError, match="duplicate"):
        compare(rows + [rows[0]])
    with pytest.raises(ValueError, match="evidence type"):
        compare(
            rows[1:]
            + [replace(rows[0], release=replace(rows[0].release, synthetic=False))]
        )
    with pytest.raises(ValueError, match="schedule"):
        compare(rows, day=10)
    with pytest.raises(ValueError, match="after report"):
        compare(rows, as_of=ORIGIN)
    with pytest.raises(ValueError, match="publication"):
        replace(rows[0], published=date(2025, 1, 31))


def test_drift_loss_categories_require_strictly_worse_error():
    rows = series()
    for i, b in enumerate(rows):
        values = [101, 101, 101, 100] if i < 6 else [99, 100.1, 100, 101]
        rows[i] = replace(
            b,
            release=replace(
                b.release, indices=dict(zip(TRAIN_CITIES, values, strict=True))
            ),
        )
    result = compare(rows)["overall"]
    assert result["tie_rows"] == 1
    assert result["flat_better_rows"] == 3
    assert result["drift_loss_reasons"] == {
        "opposite_direction": 1,
        "same_direction_overshoot": 1,
        "observed_flat": 1,
    }


def fixture_snapshot(month, url):
    published = add_months(date.fromisoformat(month + "-01"), 1).replace(day=16)
    retrieved = "2026-12-11T22:00:00+00:00"
    return {
        "kind": "city_trend_reference_only",
        "observation_month": month,
        "source_url": url,
        "snapshot_sha256": "a" * 64,
        "unit": "previous_month_equals_100",
        "geography": "city_urban_districts_not_counties",
        "training_cities_only": True,
        "historical_vintage_verified": False,
        "city_indices": dict.fromkeys(TRAIN_CITIES, 101),
        "published_at": str(published) + "T09:30:00+08:00",
        "retrieved_at": retrieved,
        "input_available_at": retrieved,
        "community_price_labels": [],
        "market_predictions": [],
    }


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(city_history, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(analysis_cli, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(city_history, "fetch_snapshot", fixture_snapshot)
    return tmp_path


def test_resume_verifies_existing_and_refuses_malformed_receipt(isolated, monkeypatch):
    directory = isolated / "early"
    month = next(iter(city_history.SOURCES))
    assert city_history.collect(directory, month)
    path = city_history.snapshot_path(directory, month)
    original = path.read_bytes()
    monkeypatch.setattr(
        city_history, "fetch_snapshot", lambda *a: pytest.fail("fetched twice")
    )
    assert not city_history.collect(directory, month)
    assert path.read_bytes() == original
    payload = json.loads(original)
    del payload["published_at"]
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="provenance"):
        city_history.collect(directory, month)
    with pytest.raises(ValueError, match="local"):
        city_history.collect(isolated.parent, month)


def test_notice_or_invalid_source_cannot_be_a_bulletin(monkeypatch):
    month, url = next(iter(city_history.SOURCES.items()))
    page = BytesIO(b"<html>Please enable JavaScript and refresh the page.</html>")
    page.url = url
    monkeypatch.setattr(market_release_2026, "urlopen", lambda *a, **kw: page)
    with pytest.raises(ValueError, match="official"):
        market_release_2026.fetch_snapshot(month, url + "?wrong")
    with pytest.raises(ValueError, match="JavaScript"):
        market_release_2026.fetch_snapshot(month, url)


def test_first_failure_stops_download_and_preserves_previous(isolated, monkeypatch):
    calls = []

    def fetch(month, url):
        calls.append(month)
        if len(calls) > 1:
            raise OSError("test interruption")
        return fixture_snapshot(month, url)

    monkeypatch.setattr(city_history, "fetch_snapshot", fetch)
    monkeypatch.setattr("sys.argv", ["history", "--directory", str(isolated)])
    with pytest.raises(RuntimeError, match="2022-01"):
        city_history.main()
    assert calls == ["2021-12", "2022-01"]
    assert len(list(isolated.glob("*.json"))) == 1


def test_receipt_integrity_schedule_phases_and_no_partial_extension(
    isolated, monkeypatch
):
    sources = {
        **city_history.auction_trend_reference.SOURCES,
        **market_release_2026.SOURCES,
    }
    raw = json.dumps(
        {"releases": [fixture_snapshot(m, u) for m, u in sources.items()]}
    ).encode()
    prior = isolated / "prior.json"
    prior.write_bytes(raw)
    monkeypatch.setattr(city_history, "PRIOR", [(prior.name, sha256(raw).hexdigest())])
    target = isolated / "report.json"
    monkeypatch.setattr("sys.argv", ["rolling", "--output", str(target)])
    run_city_rolling.main()
    with pytest.raises(ValueError, match="overwrite"):
        run_city_rolling.main()
    report = json.loads(target.read_bytes())
    assert (
        report["verified_forecast_accuracy"]
        is report["community_valuation_accuracy"]
        is None
    )
    assert len(report["sources"]) == 26
    assert report["retrieval"]["month_end"]["overall"]["n"] == 0
    assert report["retrieval"]["day_12"]["overall"]["drift_mae_pp"] is None
    p = report["publication_proxy"]["day_12"]
    assert p["overall"]["n"] == 52 and p["overall"]["drift_mae_pp"] == pytest.approx(0)
    assert {k: v["n"] for k, v in p["nonoverlapping_phases"].items()} == {
        "01/07": 8,
        "02/08": 8,
        "03/09": 8,
        "04/10": 12,
        "05/11": 8,
        "06/12": 8,
    }
    assert (
        report["publication_proxy"]["month_end"]["windows"][10]["origin"]
        == "2026-02-28"
    )
    with pytest.raises(ValueError, match="precedes"):
        run_city_rolling.build_report(None, END.replace(day=11))
    early = isolated / "early"
    with pytest.raises(FileNotFoundError):
        run_city_rolling.build_report(early, END)
    for month in city_history.SOURCES:
        city_history.collect(early, month)
    full = run_city_rolling.build_report(early, END)
    assert (
        full["first_origin_month"] == "2022-07"
        and full["last_origin_month"] == "2026-04"
    )
    assert full["publication_proxy"]["day_12"]["origin_counts"] == {"paired": 46}
    prior.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="changed"):
        run_city_rolling.build_report(None, END)
