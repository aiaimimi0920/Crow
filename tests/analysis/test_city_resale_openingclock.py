"""Refuse same-day snapshots and disallow fills outside the original dip."""

import pytest

from scripts.analysis.city_resale_openingclock import decide, snapshot
from scripts.analysis.city_resale_openingclock_source import validate


def test_reject_same_day_even_for_utc_previous_day():
    r = {"origin": "2022-06", "issued_on": "2022-06-16", "date": "2022-06-15T16:00:00Z"}
    w = {"origin": "2022-06-12", "issued_on": r["issued_on"]}
    with pytest.raises(ValueError, match="unavailable"):
        snapshot(r, w)
    with pytest.raises(ValueError, match="unexpected"):
        validate(r, r["date"], r["origin"], r["issued_on"])


def test_allow_new_signal_without_overwriting_frozen_action():
    old = {"actions": ""}
    new = {"edge": True, "certain": True, "week": False, "complete": False}
    assert decide({"actions": "P"}, old, new)["actions"] == "PD"
    assert decide(old, old, new)["actions"] == ""
    assert decide({"actions": "P"}, {"actions": "P"}, new)["actions"] == "PBD"
