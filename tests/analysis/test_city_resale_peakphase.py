from datetime import date

import pytest

from scripts.analysis.city_resale_peakphase import breadth, choose, compare, declining


def test_exclude_self_and_upper_rounding_bound():
    flags = {"a": True, "b": True, "c": False, "d": False}
    assert breadth(flags) == {"a": False, "b": False, "c": True, "d": True}
    cal = {
        date(2020, m, 1): {
            "ticks": {k: [999 if v or m == 1 else 1000] for k, v in flags.items()},
            "public_by_day": f"2020-0{m + 1}-15",
        }
        for m in (1, 2, 3)
    }
    assert declining(cal, date(2020, 3, 1), flags, "2020-04-15") == breadth(flags)
    assert declining(cal, date(2020, 2, 1), flags, "2020-04-15") == dict.fromkeys(flags)
    with pytest.raises(ValueError, match="unpublished"):
        declining(cal, date(2020, 3, 1), flags, "2020-04-14")


def test_observed_decline_and_signing_credit_independent():
    assert choose(True, 3, True, True, True, True, None) == ("SBDHPCA", None, None)
    assert choose(True, 1, False, False, True, True, None) == ("BEA", None, None)
    loan = {"state": "usable", "after": [1, 3]}
    evidence = {"status": "ok", "rise": True, "loan": loan}
    assert choose(True, 1, False, False, True, False, evidence) == (
        "SBELVF",
        True,
        True,
    )
    loan["after"] = [0, 2]
    assert choose(True, 1, False, False, True, False, evidence) == ("BEV", False, True)
    evidence["status"] = "missing_current"
    assert choose(True, 0, False, False, True, False, evidence) == ("", False, None)
    assert choose(False, 4, True, True, True, True, None)[0] == ""


def test_only_model_gate_can_differ_not_visible_market():
    def row(flag, own, run):
        return ["2021-08", "a", flag, 1, own, run, False, False]

    main = [row("A", True, 1)]
    for other, key in (
        (row("", True, 0), "market"),
        (row("", False, 1), "local"),
        (row("", False, 0), "both"),
    ):
        assert compare(main, [other])["main/" + key]["net"] == 1
    with pytest.raises(ValueError, match="unexplained"):
        compare(main, [row("", True, 1)])
    with pytest.raises(ValueError, match="selection"):
        compare(main, [])
