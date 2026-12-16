from datetime import date

import pytest

from scripts.analysis.city_registered_volume import Record
from scripts.analysis.city_resale_activelevel import choose, snapshot


def test_fallback_only_for_missing_print_not_low_or_conflict():
    apr, may = date(2021, 4, 1), date(2021, 5, 1)
    data = {
        "北京": {
            apr: [Record(apr, date(2021, 4, 30), date(2021, 5, 2), 15000)],
            may: [Record(may, date(2021, 5, 31), date(2021, 7, 12), 14999)],
        }
    }
    assert snapshot(data, "北京", "2021-06-12") is None
    assert snapshot({"深圳": {}}, "深圳", "2023-03-12") is None
    data["北京"][date(2021, 6, 1)] = []
    assert snapshot(data, "北京", "2021-07-12")["state"] == "missing"
    data["北京"][may].append(Record(may, date(2021, 5, 31), date(2021, 7, 1), 15000))
    recent = data["北京"][date(2021, 6, 1)]
    recent.append(
        Record(
            date(2021, 6, 1), date(2021, 6, 30), date(2021, 7, 4), 12000, indexed=True
        )
    )
    assert snapshot(data, "北京", "2021-07-12")["state"] == "high"
    recent.append(Record(date(2021, 6, 1), date(2021, 6, 30), date(2021, 7, 5), 14999))
    assert snapshot(data, "北京", "2021-07-12")["state"] == "low"
    assert snapshot(data, "北京", "2021-07-12", 7)["state"] == "high"
    recent.append(Record(date(2021, 6, 1), date(2021, 6, 30), date(2021, 7, 6), 15000))
    assert snapshot(data, "北京", "2021-07-12")["state"] == "mixed"
    recent.append(Record(date(2021, 6, 1), date(2021, 6, 29), date(2021, 7, 6), 15000))
    with pytest.raises(ValueError, match="full local month"):
        snapshot(data, "北京", "2021-07-12")


def test_no_borrowing_demand_or_price_evidence():
    v = {"state": "high", "recent": {"state": "high"}, "old": None}
    assert choose(True, True, True, v, None, None) == "STFGR"
    assert choose(True, True, False, v, v, v) == "F"
    assert choose(True, False, True, v, v, v) == "G"
    assert choose(False, True, True, v, v, v) == ""
    assert (
        choose(True, True, True, {**v, "state": "missing", "recent": None}, None, v)
        == "PR"
    )
