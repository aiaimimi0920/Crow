from datetime import date

import pytest

from scripts.analysis.city_resale_repair import SEP, conflict, repair, scan


def test_cycle_uses_interval_not_printed_equality():
    assert not conflict(1000, 1000, 1001, 1000)
    assert conflict(1000, 1000, 1003, 1000)
    assert conflict(1003, 1000, 1000, 1000)


def test_quarantine_does_not_mutate_source_or_change_clock():
    src = {"ticks": {"a": [1023, 1072, None]}, "public_by_day": "2015-10-23"}
    previous = date(2015, 6, 1)
    cal = {previous: src, SEP: src}
    patch = {"a": {"old": [1023, 1072], "cn": [1014, 1173]}}
    out = repair(cal, patch)
    assert out[SEP]["ticks"]["a"] == [1014, 1173, None]
    assert out[SEP]["public_by_day"] == src["public_by_day"]
    assert src["ticks"]["a"] == [1023, 1072, None]
    assert scan(cal)["duplicates"] == [["2015-06", "2015-09"]]
    assert not scan(out)["duplicates"]
    with pytest.raises(ValueError, match="not the pinned"):
        repair(out, patch)


def test_unresolved_months_record_only_research_keys():
    cal = {
        date(2015 + i // 12, 1 + i % 12, 1): {
            "ticks": {"a": [1000, 1000], "b": [1000, 1000]}
        }
        for i in range(13)
    }
    cal[date(2016, 1, 1)]["ticks"]["a"][1] = 1010
    assert scan(cal)["unresolved"] == {"2016-01": ["a"]}
