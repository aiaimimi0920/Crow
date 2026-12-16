import pytest

from scripts.analysis.inspect_wenzhou_release import csv_inventory


def test_csv_inventory_counts_rows_without_inventing_dates():
    report = csv_inventory(b"ID,price\n1,100\n1,100\n2,200\n")
    assert report["columns"] == ["ID", "price"]
    assert report["rows"] == 3
    assert report["identical_full_row_extra_occurrences"] == 1
    assert report["malformed_width_rows"] == 0


def test_csv_inventory_preserves_schema_defects():
    report = csv_inventory(b"ID,price\n1\n")
    assert report["malformed_width_rows"] == 1
    with pytest.raises(UnicodeDecodeError):
        csv_inventory(b"ID,\xff\n")
