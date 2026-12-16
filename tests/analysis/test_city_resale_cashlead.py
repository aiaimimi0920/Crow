import pytest

from scripts.analysis.city_resale_cashlead import advance, merge, stats


def report(month, alarm=True):
    return {
        "current": {"month": month, "state": "ok"},
        "prior": {"state": "ok"},
        "both": alarm,
    }


def test_no_renewal_on_repeated_report_and_quarter_limit():
    clock = None
    for i, month in enumerate(["2019-01", "2019-01", "2019-02", "2019-03", "2019-04"]):
        clock, info = advance(report(month, i < 2), i, clock)
        assert info["active"] == (1 <= i <= 3)
        assert info["age"] == i
    clock, info = advance(report("2019-05"), 5, clock)
    assert clock == ("2019-05", 5) and not info["active"]


def test_no_extension_through_bad_window_or_break():
    clock = ("2022-12", 0)
    assert not advance(report("2023-01", False), 1, clock)[1]["active"]
    bad = report("2022-12", False)
    bad["prior"]["state"] = "invalid"
    assert advance(bad, 1, clock)[1] == {"ready": False}
    with pytest.raises(ValueError, match="reversed"):
        advance(report("2022-11", False), 1, clock)
    with pytest.raises(ValueError, match="without evidence"):
        advance(dict(bad, both=True), 1, clock)


def test_branch_union_preserves_old_and_disjoint_groups():
    info = {"active": True, "age": 1}
    assert merge(False, True, info, True) == "PC"
    assert merge(False, True, info, False) == "PD"
    assert merge(False, True, dict(info, age=3), False) == "PBD"
    assert merge(True, True, info, False) == "PABCD"
    assert merge(False, False, {}, True) == ""
    assert stats([])["drop_one"] == 0
