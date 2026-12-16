from scripts.analysis.city_resale_carryimpulse import decide, impulse


def row(month, day, level):
    return {
        "observation_month": month,
        "public_by_day": day,
        "residential_yoy_tenths": level,
        "deposit_yoy_tenths": level,
        "mortgage_yoy_tenths": level,
        "residential_supply": {"starts": [1, level]},
    }


def test_current_and_preceding_report_must_both_be_visible():
    rows = [
        row("2020-12", "2021-01-17", 20),
        row("2021-02", "2021-03-16", 12),
        row("2021-03", "2021-04-16", -30),
    ]
    clock = {"origin": "2021-04-12", "issued_on": "2021-04-16"}
    assert impulse(rows, clock) == (None, None)
    later = {**clock, "issued_on": "2021-04-17"}
    assert impulse(rows, later) == ([-1] * 4, ["2021-02", "2021-03"])
    rows[1]["mortgage_yoy_tenths"] = None
    assert impulse(rows, later)[0] is None


def test_distinguish_ambiguity_from_a_missing_release():
    assert decide(1, True, None)[1] == "missing"
    assert decide(1, True, [1, 1, 0, 1])[1] == "split"
    assert not decide(1, True, [-1] * 4)[0]["H"]
    flags, tag = decide(-1, True, [-1, -1, -1, 1])
    assert tag == "old" and {a for a, v in flags.items() if v} == set("ABCHR")
    assert not decide(-1, False, [-1] * 4)[0]["B"]
