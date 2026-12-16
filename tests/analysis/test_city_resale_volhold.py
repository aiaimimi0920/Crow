import pytest

from scripts.analysis.city_resale_volhold import classify, daily, matched, prepare


def test_minimum_rate_beats_previous_maximum():
    assert not daily("2024-04-12", [[310, 330], [280, 290]])
    assert daily("2024-04-12", [[311, 330], [280, 290]])
    assert daily("2024-04-12", [None, [1, 1]]) is None
    assert classify(True, {"contract": True, "monthly": False}) == "BC"
    assert classify(True, {}) == "B"
    assert classify(False, {"weekly": True}) == "D"
    assert classify(True, {"monthly": True}) == "PBD"


def test_first_down_no_future_and_no_carry_over_gaps():
    a, b = "2020-11-12", "2020-12-12"
    up = {"k": {"R": 1, "J": 1}}
    down = {"k": {"R": -1, "J": 1}}
    initial = [(a, a, up), (b, b, down)]
    revision = [(a, "2020-11-16", up), (b, "2020-12-16", down)]
    tapes = {"initial": initial, "revision": revision}
    src = {a: {}, b: {"k": {"weekly": True}}}
    assert prepare(tapes, src) == {
        "initial": {b: {"k": {"j": 1, "votes": src[b]["k"]}}},
        "revision": {},
    }
    revision[0] = (a, b, up)
    with pytest.raises(ValueError, match="order"):
        prepare(tapes, src)


def test_absent_evidence_cannot_be_sampled():
    rows = [
        {"origin": "2020-12", "net": n, "actions": a, "votes": v}
        for n, a, v in [
            (1, "B", {}),
            (1, "PBD", {"area": True}),
            (-1, "BC", {"area": False}),
        ]
    ]
    r = matched(rows)
    assert r["expected"] == 0 and r["switchable"] == 1
