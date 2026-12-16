from scripts.analysis.city_resale_weekshift import arms, reconcile


def test_previous_week_revision_explains_level_and_direction():
    q = reconcile(90, 100, -20, 14, 135)
    assert q["revised"] and not q["fixed"] and not q["original"]
    assert q["shift"] == 1
    assert arms(q, 1) == "PBC"
    assert arms(q, -1) == "D"


def test_total_must_share_one_increment():
    assert reconcile(90, 100, -20, 14, None)["revised"]
    assert not reconcile(90, 100, -20, 14, 100)["revised"]
    assert not reconcile(90, 100, -20, 10, 135)["revised"]
    # Both differences can be reached in isolation, but have no common value.
    assert reconcile(10, 10, -90, 10, None)["revised"]
    assert reconcile(10, 10, -90, 11, 112)["revised"]
    assert not reconcile(10, 10, -90, 10, 112)["revised"]


def test_ties_and_zero():
    assert reconcile(1, 1, -100, 0, 1)["state"] == "unidentified"
    q = reconcile(100, 101, 1, 10, 101)
    assert q["original"] and q["revised"] and q["direct"] == 0
    assert arms(q, -1) == "C"
