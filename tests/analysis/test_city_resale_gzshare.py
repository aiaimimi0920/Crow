"""Contract windows, missing composition and conservative interval bounds."""

from scripts.analysis.city_resale_gzshare import bounds, classify, evidence, flags


def test_time_and_window():
    r = {
        "published": "2025-12-30",
        "shares": "-+++",
        "bp": [-440, -423],
        "explicit": True,
    }
    reports = {"2025-12": r}

    def read(m, t, delay=0, loose=False):
        return evidence(reports, m, t, delay, loose)

    assert read("2025-12", "2026-01-06", 7) == {"source": "late"}
    assert read("2025-12", "2025-12-30") == {"source": "late"}
    assert flags(read("2025-12", "2026-01-07", 7)) == "PBC"
    assert read("2026-01", "2026-02-12") == {"source": "absent"}
    r["explicit"] = False
    assert read("2025-12", "2026-01-12") == {"source": "window"}
    assert flags(read("2025-12", "2026-01-12", loose=True)) == "PBC"


def test_substitution_is_not_rising_mean_size():
    def act(s, bp=None):
        return flags({"source": "used", "shares": s, "bp": bp})

    assert act("++++") == "B"
    assert act("?+++") == "B"
    assert act("-+++", [1, 2]) == "PBD"
    assert act("????", [-8, -6]) == "C"
    assert act("+--+", [2289, 2307]) == "CD"
    assert act("-+0+") == act("-?++") == ""
    assert classify("-?++", "-+++") == "unknown"
    assert classify("-?0+", "-+++") == "no"


def test_bounds_do_not_relabel_unknown_as_down():
    rows = [
        {"source": "used", "shares": s, "actions": a, "net": v}
        for s, a, v in [
            ("-+++", "PB", 1),
            ("?+++", "B", -1),
            ("++??", "", 1),
            ("-?++", "", 1),
            ("-0??", "", -1),
        ]
    ]
    rows.append({"source": "absent", "actions": "", "net": -1})
    assert bounds(rows, "P", False) == {"uncertain": 2, "net": [0, 2]}
    assert bounds(rows, "B", False) == {"uncertain": 2, "net": [0, 2]}
    assert bounds(rows, "P", True) == {"uncertain": 3, "net": [-1, 2]}
