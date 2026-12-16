import json
from copy import deepcopy
from datetime import date
from hashlib import sha256

import pytest
from community_mapping_fixtures import mapped_payload

from src.analysis.six_month.community_mapping import curated_transactions
from src.analysis.six_month.dataset import build_examples
from src.analysis.six_month.inputs import load_transactions


def write_payload(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_same_name_phases_separate_but_reviewed_source_aliases_join(tmp_path):
    source = write_payload(tmp_path / "curated.json", mapped_payload())
    before = source.read_bytes()
    rows, digest = load_transactions(source)
    examples = build_examples(rows, [date(2022, 7, 31)])
    assert len(examples) == 2
    assert {row.target for row in examples} == {10000, 20000}
    assert {row.group[2] for row in examples} == {
        "synthetic:community:一期",
        "synthetic:community:二期",
    }
    assert all(row.target_count == 3 for row in examples)
    assert all(row.composition["input_count"] == 3 for row in examples)
    assert source.read_bytes() == before
    assert digest == sha256(before).hexdigest()


def test_real_legacy_arrays_fail_closed_without_claiming_verified_identity(tmp_path):
    rows = mapped_payload()["transactions"]
    rows[0]["synthetic"] = False
    source = write_payload(tmp_path / "bare.json", rows)
    with pytest.raises(ValueError, match="real transactions require"):
        load_transactions(source)


def test_legacy_synthetic_arrays_remain_supported(tmp_path):
    source = write_payload(
        tmp_path / "synthetic.json", mapped_payload()["transactions"]
    )
    rows, _ = load_transactions(source)
    assert len(rows) == 30


@pytest.mark.parametrize(
    "field,value",
    [
        ("address", "另一条路"),
        ("phase", "三期"),
        ("district", "江岸区"),
        ("community", "其他小区"),
        ("source", "different-source"),
        ("source_community_id", "changed-id"),
    ],
)
def test_changed_raw_identity_never_falls_back_to_name(field, value):
    payload = mapped_payload()
    payload["transactions"][0][field] = value
    with pytest.raises(ValueError, match="no exact reviewed"):
        curated_transactions(payload)


@pytest.mark.parametrize(
    "change,message",
    [
        ({"review_status": "unverified"}, "verified community-level"),
        ({"match_level": "district"}, "verified community-level"),
        ({"evidence_ref": " "}, "evidence_ref"),
        ({"resolution_note": ""}, "resolution_note"),
        ({"evidence_available_at": "2023-08-01"}, "mapping freeze"),
        ({"evidence_available_at": "2022-99-99"}, "month must be in"),
        ({"community_id": True}, "community_id"),
        ({"unexpected": "ignored?"}, "entry schema"),
    ],
)
def test_unreviewed_or_malformed_mapping_is_rejected(change, message):
    payload = mapped_payload()
    payload["community_mapping"]["entries"][0].update(change)
    with pytest.raises(ValueError, match=message):
        curated_transactions(payload)


def test_duplicate_selectors_rejected_even_when_same_target():
    payload = mapped_payload()
    entries = payload["community_mapping"]["entries"]
    entries.append(deepcopy(entries[0]))
    with pytest.raises(ValueError, match="duplicate or conflicting"):
        curated_transactions(payload)


def test_same_canonical_id_cannot_cross_districts():
    payload = mapped_payload()
    payload["community_mapping"]["entries"][1]["selector"]["district"] = "江岸区"
    with pytest.raises(ValueError, match="conflicting city/district"):
        curated_transactions(payload)


def test_bare_name_even_with_phase_is_not_identity_evidence():
    payload = mapped_payload()
    del payload["community_mapping"]["entries"][0]["selector"]["address"]
    with pytest.raises(ValueError, match="not bare names"):
        curated_transactions(payload)


def test_source_native_identity_can_replace_missing_address():
    payload = mapped_payload()
    for entry in payload["community_mapping"]["entries"]:
        entry["selector"]["source_community_id"] = entry["selector"].pop("address")
    for row in payload["transactions"]:
        row["source_community_id"] = row.pop("address")
    assert len(curated_transactions(payload)) == 30


def test_late_identity_evidence_cannot_enter_earlier_features(tmp_path):
    payload = mapped_payload()
    for entry in payload["community_mapping"]["entries"]:
        entry["evidence_available_at"] = "2023-07-01"
    source = write_payload(tmp_path / "late.json", payload)
    rows, _ = load_transactions(source)
    assert all(row.available_at == date(2023, 7, 1) for row in rows)
    assert build_examples(rows, [date(2022, 7, 31)]) == []


def test_label_identity_availability_delays_label_not_auction_features(tmp_path):
    payload = mapped_payload()
    for entry in payload["community_mapping"]["entries"]:
        if entry["selector"]["source"] == "synthetic-resale-snapshot":
            entry["evidence_available_at"] = "2023-06-01"
    source = write_payload(tmp_path / "labels.json", payload)
    rows, _ = load_transactions(source)
    examples = build_examples(rows, [date(2022, 7, 31)])
    assert len(examples) == 2
    assert {row.label_available_at for row in examples} == {date(2023, 6, 1)}


def test_mapping_order_is_not_identity_and_mapping_bytes_are_in_fingerprint(tmp_path):
    payload = mapped_payload()
    source = write_payload(tmp_path / "curated.json", payload)
    before, first_digest = load_transactions(source)
    payload["community_mapping"]["entries"].reverse()
    payload["transactions"].reverse()
    write_payload(source, payload)
    after, second_digest = load_transactions(source)
    assert before == after
    assert first_digest != second_digest


def test_mixed_synthetic_real_envelope_still_rejected(tmp_path):
    payload = mapped_payload()
    payload["transactions"][0]["synthetic"] = False
    source = write_payload(tmp_path / "mixed.json", payload)
    with pytest.raises(ValueError, match="cannot mix synthetic and real"):
        load_transactions(source)


def test_mapping_does_not_repair_invalid_original_availability():
    payload = mapped_payload()
    payload["transactions"][0]["available_at"] = "2021-01-01"
    with pytest.raises(ValueError, match="availability before transaction"):
        curated_transactions(payload)


def test_real_contract_ingestion_requires_mapping_but_does_not_certify_truth(tmp_path):
    # Exercise the real-input schema branch with invented records, without fitting.
    payload = mapped_payload()
    for row in payload["transactions"]:
        row["synthetic"] = False
    before = deepcopy(payload)
    source = write_payload(tmp_path / "schema-only.json", payload)
    rows, _ = load_transactions(source)
    assert len(rows) == 30
    assert all(not row.synthetic for row in rows)
    assert len({row.group for row in rows}) == 2
    assert payload == before


@pytest.mark.parametrize(
    "change,message",
    [
        ({"version": "unknown"}, "mapping version"),
        ({"frozen_at": "2022-01-00"}, "day"),
        ({"entries": []}, "reviewed entries"),
        ({"extra": "ignored?"}, "mapping schema"),
    ],
)
def test_invalid_manifest_is_rejected(change, message):
    payload = mapped_payload()
    payload["community_mapping"].update(change)
    with pytest.raises(ValueError, match=message):
        curated_transactions(payload)


def test_unknown_selector_fields_are_not_silently_discarded():
    payload = mapped_payload()
    payload["community_mapping"]["entries"][0]["selector"]["building"] = "1"
    with pytest.raises(ValueError, match="selector fields"):
        curated_transactions(payload)
