from datetime import date

import pytest

from scripts.analysis import city_resale_oldturn as model
from scripts.analysis.city_resale_oldturn import availability, decide, seeds


def test_missing_new_home_is_not_a_negative_vote():
    clock = {"reference_month": "2011-10", "issued_on": "2011-12-12"}
    data = {t: ("2011-11-18", {"a": 1002}) for t in ("2011-09", "2011-10")}
    assert availability(data, clock, "a", 1) is None
    data["2011-08"] = ("2011-12-13", {"a": 1001})
    with pytest.raises(ValueError, match="unpublished"):
        availability(data, clock, "a", 1)


def test_late_labels_and_nontraining_cities_not_used():
    row = {
        "target_month": "2012-12",
        "label_ready": "2013-01-18",
        "events": [["a", 1, None, 1], ["b", 1, True, 1], ["c", -1, False, -1]],
    }
    ids = {"a": "x", "b": "x", "c": "z"}
    clock = {"reference_month": "2013-01", "issued_on": "2013-02-20"}
    assert seeds([row], ids, {"x"}, clock) == [(-19, [("x", 1, True, 1)])]
    assert not seeds([row], ids, {"x"}, dict(clock, reference_month="2012-12"))
    with pytest.raises(ValueError, match="unsettled"):
        seeds([row], ids, {"x"}, dict(clock, issued_on="2013-01-18"))


def test_spacing_spans_the_history_boundary():
    event = [("a", 1, True, 1)]
    f, full, base = decide(
        [(-13, event), (-6, event), (-1, event)], [(0, event)], "b", True
    )
    assert [i for i, _, _ in full] == [0, -6, -13] and len(base) == 1
    assert f["B"] and not f["A"] and not f["D"]


def test_replay_can_settle_a_previously_scored_switch(monkeypatch):
    w = {
        "origin": "2013-05-12",
        "cities": {"a": {"forecast_pct": {"N": 1, "U": 1}, "observed_sign": -1}},
    }
    old = {**w, "reference_month": "2013-03", "issued_on": "2013-05-12"}
    last = {**w, "origin": "2014-01-12"}
    series = {
        date(2013, i, 1): {"public_by_day": "2013-04-15", "ticks": {"a": [1001]}}
        for i in (1, 2, 3)
    }
    data = ("revision", {"initial": [old]}, {"current": []})
    monkeypatch.setattr(model, "histories", lambda schedule: [0, 1])
    monkeypatch.setattr(
        model, "releases", lambda *args: [(w, {"a": (1, -1, None)}), (last, {})]
    )
    rows = model.replay(
        [w, last],
        {x["origin"]: x for x in (w, last)},
        (data, ({}, series, [])),
        {"a": "test"},
        {"test"},
    )
    assert model.settle(rows[0], {"a": "test"}, {"test"}) == [("test", 1, True, 1)]
