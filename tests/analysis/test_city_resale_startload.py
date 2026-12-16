from scripts.analysis.city_resale_startload import audit, snapshot


def reports(*args):
    return {
        m: {"observation_month": m, "public_by_day": d, "gap": gap, "faster": True}
        for m, d, gap in args
    }


def test_december_is_one_release_and_issued_day_is_excluded():
    rows = reports(("2013-12", "2014-01-20", 2), ("2014-02", "2014-03-12", -10))
    q = snapshot(rows, "2014-02-12", "2014-02-12")
    assert q["flags"] == "PABCD" and q["keys"] == ["2013-12"]
    assert snapshot(rows, "2014-03-12", "2014-03-12")["skip"] == "no_report"
    assert snapshot(rows, "2014-03-12", "2014-03-13")["flags"] == "C"


def test_rolling_gap_needs_strictly_more_than_three_units():
    rows = reports(
        ("2014-05", "2014-06-11", 5),
        ("2014-12", "2015-01-22", 6),
        ("2015-05", "2015-06-12", 2),
    )

    def run():
        return snapshot(rows, "2015-07-12", "2015-07-12")

    assert run()["rolling"] == 3 and run()["flags"] == "BC"
    rows["2014-05"]["gap"] = 4
    assert run()["flags"] == "PABCD"
    rows["2014-05"]["gap"] = None
    assert run()["skip"] == "missing" and run()["flags"] == "BC"
    rows["2014-05"]["gap"] = 4
    rows["2014-05"]["public_by_day"] = "2015-07-12"
    assert run()["skip"] == "missing"


def test_break_prohibits_splice_not_the_current_release():
    rows = reports(
        ("2022-04", "2022-05-12", 3),
        ("2022-12", "2023-01-22", 6),
        ("2023-04", "2023-05-12", 2),
    )
    q = snapshot(rows, "2023-06-12", "2023-06-12")
    assert q["flags"] == "BC" and q["skip"] == "basis"


def test_remove_all_uses_of_shared_december_and_do_not_pick_cities():
    a = {"broad_stall": True, "observed_sign": -1, "flags": "PAB"}
    w = {
        "origin": "2014-05-12",
        "reference_month": "2014-03",
        "chain": {"skip": "history"},
        "startload": {"keys": ["2014-03", "2013-12", "2013-03"], "skip": None},
        "cities": {"a": a, "b": {**a, "observed_sign": 1}},
    }
    x = {**w, "origin": "2014-06-12", "cities": {"a": a, "b": a}}
    x["startload"] = {"keys": ["2014-04", "2013-12", "2013-04"], "skip": None}
    stats = audit([w, x], ["a", "b"])
    assert stats["drop_one"] == 0
    assert stats["oracle"] == {"2014": 2} and not stats["oracle_also_quoted"]
