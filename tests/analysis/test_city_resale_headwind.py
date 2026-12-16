import pytest

from scripts.analysis.city_resale_headwind import actions, demand


@pytest.mark.parametrize("s", [-1, 1])
def test_against_old_trend(s):
    seq = [1000 - 5 * s] * 3 + [1000 + s] * 3
    r = [["2023Q1", "spending", -s, s], -s, -s]
    flags = actions(s, seq, r)
    assert flags["B"] and flags["A"] and not flags["C"]
    assert not actions(s, [1000] * 6, r)
    assert not actions(0, seq, r)
    r[1] = 0
    assert not actions(s, seq, r)["B"]
    assert actions(s, seq, r)["I"]
    with pytest.raises(ValueError):
        actions(s, seq[-3:], r)


def test_late_and_unlisted():
    q = {"2025Q1": {"visible": "2025-07-25", "net": -80, "intent": None}}
    assert demand([], q, "2025-06-12", "2025-06-21") == [None, None, 0]
    assert demand([], q, "2025-08-12", "2025-08-12") == [None, None, 0]
    q["2025Q2"] = q["2025Q1"]
    z = demand([], q, "2025-08-12", "2025-08-12")
    assert z == [None, -80, 0]
    assert actions(1, [990] * 3 + [1001] * 3, z) == {"P": True}
