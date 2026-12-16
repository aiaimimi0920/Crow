"""Counterexamples to counting the same registration twice."""

from scripts.analysis.city_resale_gzjoint import agreement, sensitivity


def vote(shares, source="used", larger=6):
    info = {"month": "2026-01", "source": source, "shares": shares, "actions": "PBCD"}
    r = {
        "month": "2025-12",
        "state": "ok",
        "V": 1,
        "W": 1,
        "R": 1,
        "M": 0,
        "larger": larger,
        "smaller": 1,
        "districts": 11,
    }
    return agreement(info, r)


def test_published_contradiction_and_unread_month_differ():
    assert vote("-+++")["actions"] == "PBCD"
    assert vote("++++")["actions"] == "BD"
    assert vote("-?++")["actions"] == "CD"
    assert vote("-+++", larger=5)["actions"] == ""
    assert vote("0+++")["votes"]["P"] == "no"
    assert vote("????")["votes"]["P"] == "unknown"
    assert vote(None, "absent")["votes"]["P"] == "missing"


def test_first_use_and_missingness():
    rows = [
        dict(
            vote(s, "used" if s else "absent"),
            origin=f"2026-0{i + 1}-12",
            net=n,
            delta=0,
        )
        for i, (s, n) in enumerate(
            [("-+++", -1), ("-+++", 1), ("-++?", -1), (None, 1), ("--++", 1)]
        )
    ]
    z = sensitivity(rows, "P")
    assert z["unique"]["net"] == -1
    assert z["all"]["net"] == 0 and z["same_month"]["n"] == 0
    assert z["unknown"] == [-1, 0] and z["missing"] == [-1, 1]
    assert z["veto"]["no"]["rescued"] == 1
