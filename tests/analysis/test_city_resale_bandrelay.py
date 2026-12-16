import pytest

from scripts.analysis.city_resale_bandrelay import (
    accepted,
    flags,
    leader,
    outcome,
    stronger,
    training,
)


def test_two_directions_and_missing():
    assert leader([999, 1000, 1001], 1) == 2
    assert leader([999, 1000, 1001], -1) == 0
    assert leader([999, 999, 1001], -1) is None
    assert leader([999, None, 1001], 1) is None
    assert leader([999, 1000, 1001], 0) is None


def test_both_can_happen():
    assert outcome([[999, 1001, 1001]] * 3, 0, 1) == (True, True)
    assert outcome([[999, 1001, 1001]] * 2 + [[1000, 1000, None]], 0, 1) is None
    assert outcome([[1001, 999, 1000]] * 3, 0, -1) == (False, True)


def test_latest_initiator_excluded():
    data: list[list[int | None]] = [[1000, 1000, 1000] for _ in range(23)]
    data.append([1001, 1000, 1000])
    data.extend([1000, 1001, 1001] for _ in range(3))
    q = training(data)
    assert q[0][1] == [1, 1, 0] and sum(a[0] for r in q for a in r) == 1
    data[-1] = [1000, None, 1000]
    assert training(data)[0][1] == [0, 0, 0]
    with pytest.raises(ValueError):
        training(data[1:])


def test_minimum_and_tie():
    assert not accepted([[1, 1, 0]])
    assert not accepted([[2, 1, 0]])
    assert not accepted([[3, 2, 2]])
    assert accepted([[1, 1, 1], [1, 1, 0]])


def test_arms_and_no_evidence():
    slots = [[[2, 2, 0], [1, 0, 0]], [[6, 0, 0], [2, 1, 0]], [[0, 0, 0], [0, 0, 0]]]
    assert flags(0, -1, slots) == "PAD"
    assert flags(0, 1, slots) == "PA"
    z = {"all": {"scores": {a: {"hits": 10 if a == "P" else 9} for a in "PABC"}}}
    assert not stronger(z, {"P": {"follow": 0, "n": 0}, "A": {"follow": 1, "n": 3}})
