import json
from datetime import date
from hashlib import sha256

import pytest

from scripts.analysis.auction_readiness import inventory


def final(root, item="1", **changes):
    row = {
        "id": item,
        "is_processed": True,
        "城市": "武汉市",
        "区": "洪山区",
        "所属小区": "合成小区",
        "交易时间": "2026-08-01",
        "成交价格": 1000000,
        "建筑面积": 100,
        "是否成交": True,
    }
    row.update(changes)
    path = root / item / "final.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
    return path


def test_source_local_duplicate_and_conflict_do_not_become_labels(tmp_path):
    roots = [tmp_path / name for name in ("a", "b", "c")]
    paths = [final(root) for root in roots]
    final(roots[0], "2")
    final(roots[1], "2", 成交价格=1200000)
    before = {p: sha256(p.read_bytes()).hexdigest() for p in paths}
    report = inventory(roots, date(2026, 12, 11))
    assert report["counts"]["completed_rows"] == 5
    duplicates = report["source_local_duplicates"]
    assert duplicates["extra_item_occurrences"] == 3
    assert duplicates["identical_payload_extra_occurrences"] == 2
    assert duplicates["preview_conflicting_item_ids"] == 1
    assert report["preview_unique_rows"] == 1
    assert report["strict_gate"]["admitted_ordinary_resale_rows"] == 0
    assert report["backtest"]["metrics"] is None
    assert before == {p: sha256(p.read_bytes()).hexdigest() for p in paths}


def test_incomplete_future_and_missing_core_are_explicit(tmp_path):
    final(tmp_path, "1", is_processed=False)
    final(tmp_path, "2", 交易时间="2027-01-01")
    final(tmp_path, "3", 建筑面积=None)
    final(tmp_path, "4", 城市="成都")
    report = inventory([tmp_path], date(2026, 12, 11))
    assert report["counts"]["incomplete_final_files"] == 1
    assert report["counts"]["future_trade_date_rows"] == 1
    assert report["counts"]["frozen_city_completed_rows"] == 2
    assert report["preview_unique_rows"] == 0
    assert report["latest_observed_trade_month"] == "2026-08"
    assert sum(report["rejected_rows"].values()) == 3


def test_invalid_final_marks_inventory_incomplete(tmp_path):
    path = final(tmp_path)
    path.write_text("[]", encoding="utf-8")
    report = inventory([tmp_path], date(2026, 12, 11))
    assert report["status"] == "incomplete_inventory"
    assert report["errors"][0]["error_type"] == "TypeError"


def test_overlapping_roots_are_refused(tmp_path):
    path = final(tmp_path)
    with pytest.raises(ValueError, match="non-overlapping"):
        inventory([tmp_path, path.parent], date(2026, 12, 11))


def test_resale_marker_does_not_authorize_an_auction_label(tmp_path):
    final(tmp_path, kind="resale")
    report = inventory([tmp_path], date(2026, 12, 11))
    assert (
        report["provenance_markers_present_not_verified"]["explicit_kind_resale"] == 1
    )
    assert report["strict_gate"]["admitted_ordinary_resale_rows"] == 0


def test_non_item_tree_is_not_traversed_and_marks_scope_incomplete(tmp_path):
    final(tmp_path, "1")
    final(tmp_path / "unknown-container", "2")
    report = inventory([tmp_path], date(2026, 12, 11))
    assert report["counts"]["final_files"] == 1
    assert report["status"] == "incomplete_inventory"
    assert report["roots"][0]["uninspected_non_item_directories"] == [
        "unknown-container"
    ]


def test_in_memory_runner_matches_local_inventory(tmp_path):
    import subprocess
    import sys

    from scripts.analysis.run_data_readiness import memory_program

    final(tmp_path)
    program, hashes = memory_program([str(tmp_path)], "2026-12-11")
    run = subprocess.run(
        [sys.executable, "-B", "-c", "exec(__import__('sys').stdin.read())"],
        input=program,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert hashes["scripts.analysis.auction_readiness"]
    assert json.loads(run.stdout) == inventory([tmp_path], date(2026, 12, 11))
