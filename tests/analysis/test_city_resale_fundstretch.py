from scripts.analysis.city_resale_fundstretch import (
    audit,
    balances,
    flags,
    gap,
    stronger,
)


def test_strict_separation():
    assert gap([10, 11, 12, 15]) == (0, -1, 0)
    assert gap([10, 11, 13, 15]) == (-1, -1, -1)
    assert gap([-10, -11, -13, -15]) == (1, 1, 1)
    assert gap([10, 19, 13, 15]) == (0, -1, 1)


def test_leave_out_and_flat_peers():
    rows = [{"a": 999, "b": 1001, "c": 1001}, {"a": 1002, "b": 1000, "c": 1001}]
    assert balances(["a", "b", "c"], rows) == {"a": [2, 1], "b": [0, 2], "c": [0, 1]}


def test_breadth_does_not_cross():
    votes = (-1, -1, -1)
    ticks = [1001, 1002, 1000]
    assert flags(1, ticks, [2, 1], votes) == "PABCDVW"
    assert flags(1, ticks, [2, 0], votes) == "AV"
    assert flags(1, ticks, [-1, -2], votes) == "AV"
    assert flags(1, ticks, [2, 1], (0, -1, 0)) == "BCW"
    assert flags(1, [1001, 1001, 1000], [2, 1], votes) == "VW"
    assert flags(-1, [999, 999, 1001], [-3, -1], (1, 1, 1)) == "PABCDVW"


def test_missing_does_not_trigger_controls():
    assert flags(1, [1002, 1002, 999], None, None) == ""
    assert flags(0, [1002, 1002, 999], [2, 1], (-1, -1, -1)) == ""


def test_report_reuse_and_known_years():
    seq = []
    for t, m in [
        ("2021-05", "2021-04"),
        ("2021-06", "2021-04"),
        ("2024-06", "2024-04"),
        ("2019-07", "2019-06"),
    ]:
        cell = {"flags": "P", "forecast_sign": {"J": 1}, "observed_sign": -1}
        seq.append({"origin": t + "-12", "plans": {"report": m}, "cities": {"x": cell}})
    d = audit(seq, ["x"])
    assert d["drop_best"] == 2 and d["drop_known"] == 1
    assert not stronger({"all": {"scores": {k: {"hits": 9} for k in "PAB"}}}, d)
