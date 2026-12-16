import pytest

from scripts.analysis.city_resale_loanlocal import compare, decide
from scripts.analysis.run_city_resale_loanlocal import reconcile


def test_strict_separation_excludes_self_and_other_provinces():
    cal = {
        j: (None, {"杭州": 1000, "温州": 1001, "宁波": 1001, "南京": 1050})
        for j in range(3)
    }
    months = list(cal)
    r = compare(cal, months, "杭州")
    assert set(r["lower"]) == {"温州", "宁波"} and not r["behind"]
    cal[1][1]["宁波"] = 1002
    assert compare(cal, months, "杭州")["behind"]
    del cal[0][1]["温州"]
    assert compare(cal, months, "杭州") == {"ready": False, "behind": False}


def test_consistent_eligibility_and_no_maturity_substitution():
    info = {"state": "ok", "long_flow": -21, "all_flow": -22}
    assert decide("杭州", info, True, "PC") == ("PB", "PBCD")
    assert decide("温州", info, True, "BD") == ("PB", "PBC")
    assert decide("温州", info, False, "BD") == ("PB", "")
    assert decide("温州", dict(info, long_flow=-20), True, "D") == ("B", "BC")
    assert decide("武汉", {"state": "ok", "all_flow": -21}, True, "C") == ("B", "B")
    assert decide("福州", {"state": "gap"}, True, "") == ("", "")
    with pytest.raises(ValueError, match="exposure"):
        decide("杭州", info, True, "C")


def test_partition_checks_not_limited_to_net_hits():
    full = {k: dict.fromkeys(("n", "net", "delta", "adverse"), 0) for k in "PBCD"}
    audit = {"all": full, "excluded": full}
    reconcile(audit, full)
    with pytest.raises(ValueError, match="exposed"):
        reconcile(audit, {**full, "D": dict(full["D"], delta=0.1)})
