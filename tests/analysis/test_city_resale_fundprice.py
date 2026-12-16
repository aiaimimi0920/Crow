import pytest

from scripts.analysis.city_resale_fundprice import clean, decision, matched, read_rate


def test_rates_need_evidence():
    old = {"actions": "PC"}

    def run(x, y, h=1):
        return decision(old, h, {"housing": x, "spread": y, "quarter": "2015Q1"})[
            "actions"
        ]

    assert run(1, 2) == "B"
    assert run(None, None) == ""
    assert run(2, -3) == "PBD"
    assert run(2, -3, -1) == "C"
    assert run(-2, -3, -1) == "PBCD"
    old["actions"] = "C"
    assert run(2, 3) == "D"
    with pytest.raises(ValueError, match="unreleased"):
        read_rate({"by": "2020-03-12"}, "2020-03-12")


def test_quarter_and_side_are_fixed():
    data = [
        {"quarter": q, "h": h, "net": n, "actions": a}
        for q, h, n, a in (
            ("x", 1, 1, "PBD"),
            ("x", 1, -1, "D"),
            ("x", -1, 1, "D"),
            ("y", 1, 1, "D"),
        )
    ]
    assert matched(data) == {"-1": 1, "1": 1}
    assert (
        clean("2015-03")
        and not clean("2016-02")
        and not clean("2022-11")
        and clean("2023-10")
    )
