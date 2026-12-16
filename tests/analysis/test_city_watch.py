import json
from copy import deepcopy
from datetime import datetime
from hashlib import sha256

import pytest

from scripts.analysis import run_city_revision as revision
from scripts.analysis import run_city_watch as watch
from scripts.analysis.city_direction import records
from scripts.analysis.city_precision import forward
from src.analysis.six_month.contracts import TRAIN_CITIES

AT = datetime.fromisoformat("2026-12-17T17:00:00+08:00")


def _sample():
    sources = [
        {
            "observation_month": f"2026-{m:02d}",
            "city_indices": dict.fromkeys(TRAIN_CITIES, 100.3),
            "public_by_day": f"2026-{m + 1:02d}-16",
            "input_available_at": "2026-12-12T10:00:00+08:00",
        }
        for m in range(5, 11)
    ]
    original = forward(records(sources, watch.AS_OF), watch.AS_OF)
    snapshot = {
        "observation_month": "2026-11",
        "kind": "city_trend_reference_only",
        "city_indices": dict.fromkeys(TRAIN_CITIES, 99.4),
        "published_at": "2026-12-15T09:30:00+08:00",
        "retrieved_at": AT.isoformat(),
        "input_available_at": AT.isoformat(),
        "source_url": revision.INDEX + "202612/t20261215_1234567.html",
        "snapshot_sha256": "a" * 64,
        "training_cities_only": True,
        "unit": "previous_month_equals_100",
        "geography": "city_urban_districts_not_counties",
        "community_price_labels": [],
        "market_predictions": [],
        "historical_vintage_verified": False,
    }
    result = revision.revise(watch.AS_OF, sources, original, snapshot, AT)
    return (
        sources,
        original,
        {
            "kind": "city_forward_revision_v1",
            "status": "updated",
            "clock": "retrieval",
            "expected_observation": "2026-11",
            "initial_sha256": revision.INITIAL_SHA,
            "previous_sha256": revision.PREVIOUS_SHA,
            "updater_sha256": watch.UPDATER_SHA,
            "source_code_sha256": revision.SOURCE_CODE,
            "verified_forecast_accuracy": None,
            "revision": result,
            "shadow_pivot": revision.shadow_pivot(original, sources[-1], result),
        },
    )


def test_shadow_flags_do_not_change_either_receipt():
    sources, original, saved = _sample()
    before = deepcopy((sources, original, saved))
    out = watch.later(sources, original, saved, AT)
    assert (sources, original, saved) == before
    assert out["revised_at"] == AT.isoformat() and out["accuracy"] is None
    assert out["last_observation"] == "2026-11" and out["target_month"] == "2027-06"
    assert out["cities"]["北京"]["group"] == "existing"
    assert (
        out["cities"]["北京"]["baseline_pct"]
        == saved["revision"]["cities"]["北京"]["updated_pct"]
    )


def test_reject_future_tampering_and_other_clocks():
    sources, original, saved = _sample()
    with pytest.raises(ValueError, match="future"):
        watch.later(sources, original, saved, AT.replace(day=16))
    with pytest.raises(ValueError, match="same-study"):
        watch.later(sources, original, {**saved, "clock": "publication_proxy"}, AT)
    saved["revision"]["cities"]["温州"]["updated_pct"] = 1.0
    with pytest.raises(ValueError, match="changed recorded"):
        watch.later(sources, original, saved, AT)


def test_validate_pinned_path_digest_and_nonempty_revision(tmp_path, monkeypatch):
    path = tmp_path / "test.json"
    monkeypatch.setattr(watch, "OUTPUT_ROOT", tmp_path)
    saved = _sample()[-1]
    raw = json.dumps(saved, ensure_ascii=False).encode()
    path.write_bytes(raw)
    digest = sha256(raw).hexdigest()
    assert watch._read_receipt(path, digest) == saved
    with pytest.raises(ValueError, match="SHA-256"):
        watch._read_receipt(path, "")
    path.write_bytes(b'{"revision":null}')
    with pytest.raises(ValueError, match="bytes"):
        watch._read_receipt(path, digest)
    with pytest.raises(TypeError, match="missing revision"):
        watch._read_receipt(path, sha256(path.read_bytes()).hexdigest())
    path.write_bytes(b'{"revision":{}}')
    with pytest.raises(TypeError, match="invalid revision header"):
        watch._read_receipt(path, sha256(path.read_bytes()).hexdigest())
    monkeypatch.setattr(watch, "OUTPUT_ROOT", tmp_path / "different")
    with pytest.raises(ValueError, match="path"):
        watch._read_receipt(path, digest)
