from scripts.analysis.city_resale_streakcross import choose, exclusion


def test_crossing_is_not_just_an_override():
    old = {"N": 1, "A": -1}
    now = {"N": -1, "U": 1, "X": 1, "Z": 1, "B": 1, "L": 1, "A": 1}
    assert choose(old, now) == "PBC"
    assert choose(old, dict(now, U=-1)) == "PBD"
    assert choose(old, dict(now, X=-1)) == "PB"
    assert choose(dict(old, N=-1), now) == "BC"
    assert not choose(dict(old, A=1), now)
    assert not choose(old, dict(now, N=0))


def test_target_month_boundaries():
    row = {
        "origin": "2020-03-12",
        "issued": "2020-03-16",
        "actions": "CD",
        "city": "甲",
    }
    other = {"ledger": []}
    cases, dates = exclusion(
        {
            "revision": {
                "audit": {
                    "primary": {"ledger": [row]},
                    "other48": other,
                    "market16": other,
                }
            }
        }
    )
    assert cases == {("2020-02", "甲")}
    assert len(dates) == 11
    assert min(dates) == "2019-10-12" and max(dates) == "2020-08-12"
