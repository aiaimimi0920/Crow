import pytest

from scripts.analysis.city_resale_bargain import (
    contrast,
    issued,
    predict,
    records,
    votes,
)

T = "2024-12-12"


def report(volume=1, firm=-1, kind="M", month="2024-11"):
    return {"month": month, "kind": kind, "volume": str(volume), "firm": str(firm)}


def test_calendar_and_duplicate_guard():
    groups = records()
    assert len(groups) == 17
    assert votes(groups["2014-05-12"], "2014-05-12")["D"] == -1
    assert issued({**report(), "published": T}) == "2025-01-12"
    with pytest.raises(ValueError, match="unmatched month"):
        issued({**report(), "published": "2025-02-01"})


@pytest.mark.parametrize(
    "r", [report(kind="P"), report(kind="B"), report(month="2024-10")]
)
def test_sensitivity_only(r):
    assert votes([r], T) == {"S": 0, "V": 0, "D": 0, "C": 0, "A": -1}


def test_conflicting_directions_never_outvoted():
    group = [report(), report(), report(0, 1, "Q")]
    assert votes(group, T)["S"] == 0
    assert votes(group, T)["V"] == 1
    assert votes([report(-1), report()], T)["S"] == 0


def test_reversal_rollback_does_not_invent_new_call():
    v = votes([report()], T)
    result = predict(2, -4, -4, v)
    assert result == {
        "S": -1,
        "V": 2,
        "D": -1,
        "C": 2,
        "A": -1,
        "H": -4,
        "R": -4,
        "T": 1,
    }
    assert predict(2, 2, 2, v)["H"] == 2
    assert predict(-4, -4, -4, v)["S"] == -4
    assert set(predict(0, 0, 0, v).values()) == {0}


def test_exact_small_sample_tail():
    ledger = [{"truth": s, "signals": {"S": s}} for s in (1, 1, -1, -1, 0)]
    assert contrast(ledger) == {
        "narrow": [2, 2],
        "wide": [2, 0],
        "difference": 1,
        "tail": 1 / 6,
    }
    assert contrast(ledger[:2])["tail"] is None
