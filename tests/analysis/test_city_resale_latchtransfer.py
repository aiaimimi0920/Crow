"""No estimates from missing, live, overlapping or self-donated labels."""

from datetime import date

from scripts.analysis.city_resale_latchtransfer import (
    accepts,
    combine,
    prefix,
    settle,
    transfer,
)


def m(i):
    return date(2020, i, 1)


def test_cut_and_half_year():
    cal = {m(i): (m(i), {"X": 999, "Y": 1001}) for i in range(1, 13)}
    r = {"T": 1, "A": 1, "L": 1}
    archive = [(m(i), {"X": r, "Y": r}) for i in (1, 2, 6)]
    assert not settle(cal, m(1), m(7), m(9))
    assert not settle(cal, m(1), m(9), m(7))
    spans = prefix(cal, archive, "T", "Y", m(12), m(12))
    assert list(spans) == ["2020-01"] and spans["2020-01"]["n"] == 1
    assert accepts(spans, True)
    assert not accepts(prefix(cal, archive, "T", "X", m(12), m(12)), False)
    cal[m(3)] = (m(12), {})
    assert not settle(cal, m(1), m(11), m(12))


def test_calendar_weights_and_no_double_flip():
    q = {"a": {"n": 1, "mean": [1, 1, 1]}, "b": {"n": 100, "mean": [-0.1, 1, 1]}}
    assert not accepts({}, False)
    assert transfer(True, q, {}, False) == "PBCD"
    assert transfer(True, q, {}, True) == ""
    assert transfer(False, q, {}, False) == "C"
    assert transfer(False, {}, q, False) == "D"
    assert combine(True, True, True) == "PBCD"
    assert combine(False, False, True) == "D"
