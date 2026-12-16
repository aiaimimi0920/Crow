"""NO network requests in CI: freeze the initial call, append only on a fresh month."""

import json
import ssl
from copy import deepcopy
from datetime import date, datetime
from hashlib import sha256
from unittest.mock import Mock
from urllib.error import URLError

import pytest

from scripts.analysis import run_city_revision as revision
from scripts.analysis.city_direction import records
from scripts.analysis.city_precision import forward
from src.analysis.six_month.contracts import TRAIN_CITIES

ORIGIN = date(2026, 12, 12)
AT = datetime.fromisoformat("2026-12-16T08:00:00+08:00")
ANCHOR = "./202611/t20261116_1965836.html"
NEW = "./202612/t20261215_1234567.html"


def link(month, href):
    return f'<a title="2026年{month}月份70个大中城市商品住宅销售价格变动情况" href="{href}">short</a>'.encode()


def test_one_retry_for_interrupted_public_get_not_for_bad_cert_or_data():
    eof = URLError(ssl.SSLEOFError())
    recover = Mock(side_effect=[eof, b"page"])
    assert revision._read_once_more(recover) == b"page"
    outage = Mock(side_effect=eof)
    with pytest.raises(URLError):
        revision._read_once_more(outage)
    assert outage.call_count == 2
    for failure in (
        URLError(ssl.SSLCertVerificationError()),
        ValueError("invalid page"),
    ):
        reject = Mock(side_effect=failure)
        with pytest.raises(type(failure)):
            revision._read_once_more(reject)
        reject.assert_called_once()


def test_find_by_month_not_top_link_or_mobile_truncation(monkeypatch):
    pages = [link(11, NEW) * 3, link(10, ANCHOR)]
    monkeypatch.setattr(revision, "read_index", lambda url: pages.pop(0))
    found, proof = revision.discover(date(2026, 11, 1), revision.INDEX + ANCHOR[2:])
    assert found == revision.INDEX + NEW[2:]
    assert (
        len(proof) == 2 and proof[0]["sha256"] == sha256(link(11, NEW) * 3).hexdigest()
    )


def test_pending_requires_previous_month_and_never_creates_revision(monkeypatch):
    monkeypatch.setattr(revision, "read_index", lambda url: link(10, ANCHOR))
    found, evidence = revision.discover(date(2026, 11, 1), revision.INDEX + ANCHOR[2:])
    assert found is None and evidence
    assert revision.record({"revision": None}) is None
    monkeypatch.setattr(revision, "read_index", lambda url: link(11, NEW))
    with pytest.raises(ValueError, match="last known"):
        revision.discover(date(2026, 11, 1), revision.INDEX + ANCHOR[2:])


@pytest.mark.parametrize(
    "raw",
    [
        b"not an index",
        link(10, ANCHOR) + link(11, "https://example.invalid/offsite"),
        link(10, ANCHOR) + link(11, NEW) + link(11, NEW.replace("1234567", "7654321")),
        link(10, NEW),
        link(10, ANCHOR.replace("202611/", "202610/")),
    ],
)
def test_ambiguous_changed_or_wrong_directory_is_not_pending(monkeypatch, raw):
    monkeypatch.setattr(revision, "read_index", lambda url: raw)
    with pytest.raises(ValueError):
        revision.discover(date(2026, 11, 1), revision.INDEX + ANCHOR[2:])


def sample():
    prior = [
        {
            "observation_month": f"2026-{m:02d}",
            "city_indices": dict.fromkeys(TRAIN_CITIES, 100.3),
            "public_by_day": f"2026-{m + 1:02d}-16",
            "input_available_at": "2026-12-12T15:00:00+08:00",
        }
        for m in range(5, 11)
    ]
    initial = forward(records(prior, ORIGIN), ORIGIN)
    snapshot = {
        "kind": "city_trend_reference_only",
        "observation_month": "2026-11",
        "published_at": "2026-12-15T09:30:00+08:00",
        "retrieved_at": "2026-12-16T00:00:00+00:00",
        "input_available_at": "2026-12-16T00:00:00+00:00",
        "historical_vintage_verified": False,
        "snapshot_sha256": "0" * 64,
        "source_url": revision.INDEX + NEW[2:],
        "city_indices": dict.fromkeys(TRAIN_CITIES, 99),
        "unit": "previous_month_equals_100",
        "geography": "city_urban_districts_not_counties",
        "training_cities_only": True,
        "community_price_labels": [],
        "market_predictions": [],
    }
    return prior, initial, snapshot


def test_update_uses_retrieval_not_publication_and_original_is_untouched():
    prior, initial, s = sample()
    before = deepcopy(initial)
    result = revision.revise(ORIGIN, prior, initial, s, AT)
    assert (
        initial == before
        and result["target_month"] == "2027-06"
        and result["accuracy"] is None
    )
    assert result["wait_days"] == 4 and result["revised_at"] == AT.isoformat()
    assert set(result["cities"]) == set(TRAIN_CITIES)
    c = result["cities"]["北京"]
    assert c["direction_changed"] and c["initial_pct"] > 0
    assert c["updated_pct"] == pytest.approx(100 * (1.003**2 * 0.99 - 1))


@pytest.mark.parametrize(
    "key,value",
    [
        ("observation_month", "2026-12"),
        ("input_available_at", "2026-12-15T09:30:00+08:00"),
        ("training_cities_only", False),
        ("source_url", "https://example.invalid/topic.html"),
        ("published_at", "2026-12-17T09:30:00+08:00"),
    ],
)
def test_reject_unrelated_or_mislabeled_snapshot(key, value):
    prior, initial, s = sample()
    with pytest.raises(ValueError):
        revision.revise(ORIGIN, prior, initial, {**s, key: value}, AT)


def test_no_backfilled_revision_or_changed_initial():
    prior, initial, s = sample()
    for wrong in (
        AT.replace(day=12),
        AT.replace(year=2027, month=1),
        AT.replace(day=17),
        AT.replace(hour=7),
        AT.replace(tzinfo=None),
    ):
        with pytest.raises(ValueError):
            revision.revise(ORIGIN, prior, initial, s, wrong)
    initial["cities"]["北京"]["warning"] = "changed"
    with pytest.raises(ValueError, match="frozen"):
        revision.revise(ORIGIN, prior, initial, s, AT)


def test_second_record_cannot_replace_the_first(tmp_path, monkeypatch):
    import src.analysis.six_month.__main__ as cli

    monkeypatch.setattr(revision, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    result = {"revision": revision.revise(ORIGIN, *sample(), AT)}
    path = revision.record(result)
    before = path.read_bytes()
    with pytest.raises(ValueError, match="overwrite"):
        revision.record(result)
    assert path.read_bytes() == before


def test_pivot_is_separate_and_uses_each_calls_own_observation():
    prior, initial, snapshot = sample()
    snapshot["city_indices"] = dict.fromkeys(TRAIN_CITIES, 99.9)
    updated = revision.revise(ORIGIN, prior, initial, snapshot, AT)
    before = deepcopy(updated)
    standard = updated["cities"]["北京"]["updated_pct"]
    assert standard > 0
    shadow = revision.shadow_pivot(initial, prior[-1], updated)
    assert (
        shadow["initial_pct"]["北京"]
        == initial["cities"]["北京"]["forecast_pct"]["initial"]
    )
    assert shadow["updated_pct"]["北京"] == -standard / 2
    assert shadow["accuracy"] is None and updated == before
    assert revision.shadow_pivot(initial, prior[-1], None)["updated_pct"] is None
    with pytest.raises(ValueError, match="last initial observation"):
        revision.shadow_pivot(initial, prior[-2], updated)


def test_probe_records_matching_release_and_rechecks_fingerprints(
    tmp_path, monkeypatch
):
    import src.analysis.six_month.__main__ as cli

    class Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz)

    def pin(name, payload):
        file = tmp_path / name
        raw = json.dumps(payload).encode()
        file.write_bytes(raw)
        digest = sha256(raw).hexdigest()
        monkeypatch.setattr(revision, name, file)
        monkeypatch.setattr(revision, name + "_SHA", digest)
        return digest

    prior, initial, snapshot = sample()
    prior[-1]["source_url"] = revision.INDEX + ANCHOR[2:]
    code = tmp_path / "predict.py"
    code.write_bytes(b"frozen")
    digest = pin("PREVIOUS", {"sources": prior})
    pin(
        "INITIAL",
        {
            "previous_sha256": digest,
            "forward": initial,
            "code_sha256": {code.name: sha256(code.read_bytes()).hexdigest()},
        },
    )
    monkeypatch.setattr(revision, "ROOT", tmp_path)
    monkeypatch.setattr(revision, "SOURCE_CODE", {})
    monkeypatch.setattr(revision, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(cli, "OUTPUT_ROOT", tmp_path)
    monkeypatch.setattr(revision, "datetime", Now)
    monkeypatch.setattr(
        revision, "read_index", lambda url: link(10, ANCHOR) + link(11, NEW)
    )
    monkeypatch.setattr(revision, "fetch_snapshot", lambda month, url: snapshot)
    result = revision.probe()
    assert (
        result["status"] == "updated" and result["verified_forecast_accuracy"] is None
    )
    assert (
        result["previous_sha256"] == digest
        and result["expected_observation"] == "2026-11"
    )
    assert json.loads(revision.record(result).read_bytes()) == result
    snapshot["source_url"] = snapshot["source_url"].replace("1234567", "7654321")
    with pytest.raises(ValueError, match="unexpected bulletin source"):
        revision.probe()
    code.write_bytes(b"modified")
    with pytest.raises(ValueError, match="frozen input changed"):
        revision.probe()
