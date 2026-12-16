from datetime import date

import pytest

from scripts.analysis.city_resale_rolloff import decide, periods, poll


def test_replacement_uses_two_release_clocks_and_rounding_margin():
    data = {
        date(2014, i, 1): {
            "public_by_day": f"2014-0{i + 1}-18",
            "ticks": {"a": [v], "b": [2000 - v]},
        }
        for i, v in enumerate([1002, 1004, 1003, 1003], 1)
    }
    old = {
        "origin": "2014-05-12",
        "reference_month": "2014-03",
        "issued_on": "2014-05-12",
    }
    now = dict(old, reference_month="2014-04", issued_on="2014-05-18")
    assert poll(data, old, now, "ab") == {"a": (1, 0), "b": (-1, 0)}
    data[date(2014, 4, 1)]["ticks"]["b"] = [996]
    assert poll(data, old, now, "b")["b"] == (-1, -1)
    with pytest.raises(ValueError, match="unpublished"):
        poll(data, old, dict(now, issued_on="2014-05-17"), "ab")
    with pytest.raises(ValueError, match="unpublished"):
        poll(data, dict(old, issued_on="2014-04-17"), now, "ab")


@pytest.mark.parametrize("s", [-1, 1])
def test_exclude_self_and_require_stability_even_when_tied(s):
    v = {"a": (s, -s), "b": (0, s), "c": (0, -s)}
    h, r = decide(v, "a", s)
    assert h["C"] and not h["B"] and r == [s, True, -1, 0, -1]
    v["d"] = (0, -s)
    h, r = decide(v, "a", s)
    assert h["B"] and not h["C"]
    v["a"] = (0, s)
    h, r = decide(v, "a", s)
    assert h["A"] and not h["B"] and not h["C"]


def test_time_slices_are_fixed_before_filtering():
    assert "quarter_1" in periods("2016-07-12")
    assert "quarter_2" in periods("2016-08-12")
    assert "wave" in periods("2014-06-12")
    assert "without_both" not in periods("2021-12-12")
    with pytest.raises(ValueError, match="outside"):
        list(periods("2026-05-12"))
