from datetime import date

import pytest

from scripts.analysis.city_resale_entryexit import classify, intervene


def test_new_and_expired_print_are_separate_contributions():
    for s in (-1, 1):

        def case(*values, s=s):
            return classify([1000 + s * x for x in values], s)

        assert case(-10, 2, 2, 1) == ("exit", True)
        assert case(-3, 1, 0, 1) == ("exit", False)
        assert case(-2, 1, 0, 1)[0] == ("both" if s < 0 else "exit")
        assert case(-2, 1, 0, 5) == ("both", False)
        assert case(-1, -1, 0, 4) == ("entry", False)
        assert case(-6, -1, 0, 4) == ("neither", False)
        assert case(0, 0, 0, 2) == ("other", False)


def test_tiny_compound_loss_is_not_a_tie():
    assert classify([990, 999, 1001, 1002], 1) == ("neither", False)
    assert classify([1010, 999, 1001, 998], -1) == ("exit", False)


INFO = {"issued_on": "2024-05-17", "reference_month": "2024-04"}
F = {"B": 1, "A": 1, "N": 1, "D": 1, "R": 1}


def sample():
    return {
        date(2024, m, 1): {"public_by_day": INFO["issued_on"], "ticks": {"x": [v]}}
        for m, v in enumerate([990, 1002, 1002, 1001], 1)
    }


def test_gate_on_new_home_not_parent_risk_availability():
    f, tag = intervene(F, -1, sample(), INFO, "x", (1001, 1000))
    assert tag == "exit_unbacked" and f["H"] == f["P"] == f["T"] == 1
    assert f["B"] == f["L"] == f["C"] == f["Y"] == -0.5
    g, tag = intervene(dict(F, R=-0.5), -1, sample(), INFO, "x", (1001, 1001))
    assert tag == "exit_backed" and g["B"] == g["P"] == 1 and g["Y"] == -0.5


def test_no_revision_data_used_for_initial_or_non_switch():
    for old in (None, 0, 1):
        f, tag = intervene(dict(F, B=-0.5), old, {}, INFO, "x", (1001, 1001))
        assert tag is None and f["B"] == f["H"] == f["Y"] == -0.5
    cal = sample()
    cal[date(2024, 4, 1)]["public_by_day"] = "2024-05-18"
    with pytest.raises(ValueError, match="unpublished"):
        intervene(F, -1, cal, INFO, "x", (1001, 1000))
    with pytest.raises(ValueError, match="different revision"):
        intervene(F, -1, sample(), INFO, "x", (1002, 1000))
