import math
from pathlib import Path

import pytest

from scripts.analysis.inspect_beijing_labels import (
    REQUIRED,
    inspect_release,
    inspect_rows,
    parse_sale,
)


def sale(**changes):
    row = {
        "url": "https://bj.lianjia.com/chengjiao/BJ0001.html",
        "id": "BJ0001",
        "Cid": "1110001",
        "tradeTime": "2016-02-29",
        "price": "20000",
        "square": "100",
        "district": "1",
        "totalPrice": "200",
    }
    row.update(changes)
    return row


def test_source_event_dedup_is_not_curated_identity():
    rows, report = inspect_rows([sale(), sale()], REQUIRED)
    assert len(rows) == 1
    assert report["extra_source_event_occurrences"] == 1
    assert report["strict_gate"]["admitted_rows"] == 0
    assert not report["strict_gate"]["physical_asset_identity_verified"]
    assert not report["strict_gate"]["historical_availability_verified"]


def test_conflicting_event_and_ambiguous_community_excluded():
    a = sale()
    b = sale(price="21000")
    c = sale(id="BJ0002", url="http://bj.lianjia.com/chengjiao/BJ0002.html")
    d = sale(
        id="BJ0003", url="http://bj.lianjia.com/chengjiao/BJ0003.html", district="2"
    )
    rows, report = inspect_rows([a, b, c, d], REQUIRED)
    assert rows == []
    assert report["conflicting_valid_event_ids"] == 1
    assert report["community_ids_with_multiple_district_codes"] == 1


@pytest.mark.parametrize(
    "changes",
    [
        {"tradeTime": "2016-02-30"},
        {"tradeTime": "20160229"},
        {"tradeTime": "2020-01-01"},
        {"price": "nan"},
        {"price": "inf"},
        {"square": "0"},
        {"district": "99"},
        {"Cid": ""},
        {"Cid": "１２３"},
        {"url": "https://another.example/chengjiao/BJ0001.html"},
        {"url": "https://bj.lianjia.com/chengjiao/BJ0002.html"},
    ],
)
def test_invalid_source_row_is_explicitly_counted(changes):
    rows, report = inspect_rows([sale(**changes)], REQUIRED)
    assert rows == []
    assert sum(report["rejected_rows"].values()) == 1


def test_current_snapshot_attributes_do_not_enter_source_record():
    original = parse_sale(sale())
    assert (
        parse_sale(sale(communityAverage="999999", DOM="10000", followers="9999"))
        == original
    )
    assert math.isclose(original.unit_price, 20000)


def test_price_ratio_diagnostic_does_not_crash_or_filter_underflow():
    rows, report = inspect_rows([sale(price="1e-200", square="1e-200")], REQUIRED)
    assert len(rows) == 1
    assert report["counts"]["price_ratio_unavailable"] == 1
    assert (
        report["price_unit_diagnostic"]["median_totalPrice_times_10000_div_price_area"]
        is None
    )


def test_gate_counts_reconcile_and_normalize_event_whitespace():
    rows, report = inspect_rows(
        [sale(), sale(id=" BJ0001 "), sale(price="0")], REQUIRED
    )
    assert len(rows) == 1
    assert report["counts"]["raw_rows"] == 3
    assert report["valid_unique_event_ids"] == 1
    assert report["valid_extra_event_occurrences"] == 1
    assert report["source_event_ids"] == 1
    assert report["extra_source_event_occurrences"] == 2
    assert sum(report["rejected_rows"].values()) == 1


def test_schema_and_row_width_fail_closed():
    with pytest.raises(ValueError, match="required source columns"):
        inspect_rows([], {"price"})
    rows, report = inspect_rows([sale(price=None)], REQUIRED)
    assert rows == []
    assert report["rejected_rows"]["malformed CSV row"] == 1


def test_unreviewed_release_bytes_rejected_without_extraction(tmp_path: Path):
    path = tmp_path / "new.zip"
    path.write_bytes(b"not the inspected publisher release")
    with pytest.raises(ValueError, match="original publisher"):
        inspect_release(path)
