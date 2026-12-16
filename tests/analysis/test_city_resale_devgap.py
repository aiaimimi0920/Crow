from scripts.analysis.city_resale_devgap import actions, select


def test_missing_or_flat_peer_is_not_a_negative_vote():
    assert not actions(True, None)
    assert actions(True, 0) == "C"
    assert actions(True, -1) == "PCD"
    assert actions(True, 2) == "BC"
    assert actions(False, -1) == "D"


def test_selection_only_among_covered_strong_peers():
    rows = [
        {"origin": "a", "net": n, "actions": a}
        for n, a in ((-1, "PCD"), (1, "BC"), (-1, ""), (1, "D"))
    ]
    rows.append({"origin": "b", "net": -1, "actions": "PCD"})
    q = select(rows)
    assert (
        q["choices"] == 1
        and q["eligible"] == 3
        and q["expected"] == -1
        and q["best"] == 0
    )
