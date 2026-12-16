from datetime import date

from scripts.analysis.city_resale_cashpeer import (
    ceiling,
    choices,
    settle,
    transport,
    vote,
)


def test_strictly_after_last_publication_and_equal_city_weight():
    event = {"origin": "2018-01-12", "calls": {"唐山": 1, "石家庄": 2}}
    cal = {
        date(2018, i, 1): (date(2018, i + 1, 15), {"唐山": 998, "石家庄": 1002})
        for i in range(2, 8)
    }
    assert settle([event], {}, date(2018, 7, 30)) == []
    assert settle([event], cal, date(2018, 8, 15)) == []
    assert settle([event], cal, date(2018, 8, 16))[0]["gain"] == 0


def test_other_province_and_half_year_spacing_per_class():
    e = {
        "province": "江苏",
        "key": "110111",
        "origin": "2018-01-12",
        "ready": "2018-08-15",
        "gain": 1,
        "delta": -1,
    }
    rows = [
        e,
        dict(e, origin="2018-06-12", gain=-1),
        dict(e, origin="2018-07-12"),
        dict(e, province="河北", delta=2),
    ]
    v = vote(rows, "福建", "110")
    assert v["n"] == 2 and v["accepted"] == 1 and len(v["sources"]["江苏"]) == 2
    assert vote(rows, "江苏", "110")["n"] == 1
    assert vote(rows, "福建", "110000")["n"] == 0


def test_all_evidence_must_agree():
    one = {"accepted": 1, "n": 1}
    two = {"accepted": 2, "n": 2}
    none = {"accepted": 0, "n": 0}
    assert choices(False, {"now": one, "both": none, "local": two}) == "BD"
    assert choices(True, None) == "PABCD"
    assert choices(False, {"now": two, "both": two, "local": one}) == "PBC"


def test_hindsight_cannot_choose_within_class():
    a = {"city": "福州", "province": "福建", "key": "101010", "net": 1}
    b = dict(a, city="武汉", province="湖北", key="101000", net=-1)
    assert ceiling([a, b], 3)["upper"] == 0
    assert ceiling([a, b], 6)["upper"] == 1
    assert transport([a, b])["3"]["福建"]["old_net"] == {"101": -1}
