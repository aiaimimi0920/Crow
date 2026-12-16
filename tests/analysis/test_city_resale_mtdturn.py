"""The two paths are distinct, with no silent imputation."""

from scripts.analysis.city_resale_mtdturn import action, overlap, volume


def test_disjoint_votes():
    assert action(True, None)["actions"] == "PB"
    assert action(False, True)["actions"] == "PC"
    assert action(True, True)["actions"] == "PBCD"
    assert action(None, None) == {"actions": "", "volume": None, "policy": None}


def test_pace_after_checks_and_half_grid():
    a = {"end": "2022-05-20", "code": "a", "cities": {"q": [20, -42]}}
    b = {"end": "2022-06-24", "code": "b", "cities": {"q": [25, -40]}}
    check = {k: {"q": {"reject": []}} for k in ("a", "b")}
    assert volume(a, b, check, "q") is False
    b["cities"]["q"][0] += 1
    assert volume(a, b, check, "q") is True
    check["b"]["q"]["reject"].append("month")
    assert volume(a, b, check, "q") is None


def test_same_price_distinct_targets():
    def batch(t):
        return {
            "signal": {"primary": {}},
            "audit": {
                "primary": {
                    "ledger": [{"origin": t, "city": "q", "net": 1, "actions": "PB"}]
                }
            },
        }

    z = overlap({"initial": batch("2023-01-12"), "revision": batch("2022-12-12")})
    assert z["q"]["tables"] == 1 and z["q"]["target_months"] == 7
