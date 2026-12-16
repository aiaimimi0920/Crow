import pytest

from scripts.analysis.city_resale_sectorwatch import rotations, signal
from scripts.analysis.city_sector_source import classify, load
from scripts.analysis.run_city_resale_sectorwatch import ROOT, SOURCE


def test_explicit_contraction_not_omission():
    body = "服务业商务活动指数为53.0%。"
    assert classify([body + "保险业低于临界点。"], False) == "unlisted"
    assert classify([body + "房地产等行业位于收缩区间。"], False) == "below"
    assert (
        classify(["industrybusinessactivity:realestatewasbelowthethreshold."], True)
        == "below"
    )
    with pytest.raises(ValueError):
        classify([body + "房地产位于临界点以上，住宿业低于临界点。"], False)
    with pytest.raises(ValueError):
        classify(["realestatebelowthethreshold"], True)


def test_clock_order_content_threshold():
    t = "2020-08-12"
    book = load((ROOT / SOURCE).read_bytes())
    assert signal(t, t, book, "paired")["actions"] == "PBCD"
    assert signal(t, "2020-08-03", book, "paired") is None
    assert signal(t, t, book, "strict") is None
    assert signal(t, t, book, "retrieved") is None
    book["2020-07"]["orders"] = 500
    assert signal(t, t, book, "paired")["actions"] == "BC"
    book["2020-06"]["below"] = True
    assert signal(t, t, book, "paired")["actions"] == "C"
    del book["2020-06"]
    assert not signal(t, t, book, "paired")


def test_calendar_conflicts():
    data = (ROOT / SOURCE).read_bytes()
    for bad in (
        data + b"\n" + data.splitlines()[1],
        data.replace(b"below", b"unlisted", 1),
        data.replace(b"+08:00", b"+07:00", 1),
        data.replace(b"2018-01,copy", b"2018-01,unknown", 1),
    ):
        with pytest.raises(ValueError):
            load(bad)


def test_rotate_all_active_months_in_year_together():
    gains = {"2018-01": 2, "2018-02": -3, "2018-03": 1, "2019-01": 4, "2019-02": -1}
    times = {
        t: {"actions": "P" if t in ("2018-01", "2018-02", "2019-01") else ""}
        for t in gains
    }
    r = rotations(times, gains)
    assert r == {
        "total": 6,
        "net": 3,
        "ge": 2,
        "distribution": {"3": 1, "-2": 1, "2": 2, "-3": 1, "7": 1},
    }
    assert rotations({}, {})["total"] == 1
