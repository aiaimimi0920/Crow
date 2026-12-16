from datetime import date

from scripts.analysis.city_resale_askcredit import decisions, direct, early, local, mask


def item(text, quote="-1", volume="-1", period="W"):
    return {
        "anchor": text,
        "quote": quote,
        "volume": volume,
        "period": period,
        "id": "1",
        "published": "2013-11-05",
    }


def test_no_indirect_downgrade():
    assert direct(item("降价房源占比升至89.8%"))
    assert direct(item("下调挂牌价的比例上升"))
    for r in [
        item("涨价占比下降"),
        item("报价指数下降"),
        item("降价占比上升", period="L"),
        item("降价比例减少", quote="1"),
        item("降价比例增加", volume=""),
    ]:
        assert not direct(r)


def test_no_data_or_conflict():
    t = "2013-11-12"
    for rows in [
        [],
        [item("降价比例", volume="")],
        [item("降价比例"), item("反向", quote="1")],
    ]:
        assert not local({("北京", t): rows}, {}, t, "北京")


def test_clock_and_sign():
    t = "2013-11-12"
    assert not early("2013-11-05", t) and early("2013-11-04", t)
    reports = {("北京", t): [item("降价占比升高")]}
    x = local(reports, {}, t, "北京")
    assert mask(x, False) == "DA" and mask(x, True) == "PHBNDAV"
    assert mask({**x, "direct": []}, True) == "BNAV"
    assert mask({**x, "volume": 1}, True) == ""
    tape = [(t, t, {"北京": {"joint": 1}})]
    rates = {
        date(2013, 6, 1): {"strict": "2013-08-02", "bp": 500, "quarter": "2013Q2"},
        date(2013, 9, 1): {"strict": t, "bp": 502, "quarter": "2013Q3"},
    }
    assert decisions(tape, reports, {}, rates)[0]["actions"] == "DA"
    rates[date(2013, 9, 1)]["strict"] = "2013-11-04"
    row = decisions(tape, reports, {}, rates)[0]
    assert row["actions"] == "PHBNDAV" and not row["delayed"]
    rates[date(2013, 9, 1)]["bp"] = 501
    assert decisions(tape, reports, {}, rates)[0]["actions"] == "DA"
