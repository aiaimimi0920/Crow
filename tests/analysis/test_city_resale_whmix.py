import pytest

from scripts.analysis.city_resale_whmix import apart, flags, wuhan
from scripts.analysis.city_resale_whmix_source import compatible, parse

TEXT = "新建住房网签销售面积为249.06万平方米（22372套）。90㎡－120㎡（含120㎡）户型的新建住房销量占比最大，为51.58%；120㎡－144㎡（含144㎡）销量占比为27.74%；90㎡以下（含90㎡）占比为12.29%；144㎡以上销量占比为8.39%。"


def test_reorder_and_integer_coverage():
    r = parse(TEXT)
    assert r["shares"] == ["12.29", "51.58", "27.74", "8.39"]
    assert r["units_ok"] and r["units"] == 22372
    assert parse(TEXT.replace("22372", "2.24万"))["units"] is None
    assert not compatible(r["shares"], 3)
    assert not compatible(["20"] * 4, None)
    with pytest.raises(ValueError):
        parse(TEXT.replace("144㎡以上", "90㎡以下（含90㎡）"))


def test_strict_clock_half_cell_and_one_shot():
    b = parse(TEXT)
    b.update(by="2020-12-02", scope="A")
    a = dict(b, shares=["12.28", "50.57", "29.14", "11.76"], units=18269)
    seen = set()
    book = {"2020-09": a, "2020-10": b}

    def read():
        return wuhan(book, "2020-12-12", "2020-12-12", 0, seen)

    assert wuhan(book, "2020-12-12", "2020-12-09", 7, seen)["source"] == "late"
    a["edge"] = 140
    assert read()["source"] == "scope"
    a["edge"] = 144
    assert read()["shares"] == "0+--"
    assert read()["source"] == "repeat"
    assert flags("++--", True) == "PBD"
    assert flags("?+--", True) == "D"
    assert flags("--++", False) == "C"
    assert flags("++--", False) == "B"


def test_nonoverlap():
    assert not apart({"origin": "2021-05-12", "city": "武汉"})
    assert apart({"origin": "2021-06-12", "city": "武汉"})
    assert not apart({"origin": "2025-08-12", "city": "广州"})
