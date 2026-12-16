from fractions import Fraction as Q

import pytest

from scripts.analysis.city_resale_pathdrift import estimate


def test_missing_month_is_not_a_36_month_window():
    x = dict.fromkeys(range(37), Q(1, 2))
    del x[1]
    assert estimate(["", 36, 0, 0, "1/2", None, "1/2"], x, x, 36) is None
    with pytest.raises(ValueError, match="unavailable"):
        estimate([], x, x, 35)


def test_stale_states_do_not_get_recent_votes():
    base = dict.fromkeys(range(72), Q(0))
    base.update(dict.fromkeys(range(36), Q(1)))
    old = dict.fromkeys(range(36), Q(1))
    z = estimate(["P", 36, 0, 0, "1", None, "1/2"], base, old, 71)
    assert z["age"] == 36 and z["scores"]["adjusted"] == Q(1, 2)
    assert z["scores"]["local"] is None and not z["actions"]


@pytest.mark.parametrize("p", [0, 1])
def test_risk_is_clipped_and_prior_action_is_required(p):
    base = dict.fromkeys(range(36), Q(1 - p))
    recent = dict.fromkeys(range(36, 72), Q(p))
    v = estimate(["", 36, 0, 0, str(p), None, "1/2"], base | recent, recent, 71)
    assert v["scores"]["adjusted"] == p
    assert v["actions"] == ("BCD" if p else "")
