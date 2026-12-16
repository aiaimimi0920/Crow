"""Removing an invalid row must also change the peer benchmark and minimum count."""

from scripts.analysis.city_resale_mtdguard import admissible, flags, recast


def test_need_clean_adjacent_prior_for_primary():
    q = {"prev_failed": False, "reject": [], "extra": []}
    assert flags(q, "2024-08-30", "2024-08-23") == "PBCD"
    assert flags(q, "2024-08-30", "2024-08-16") == "BCD"
    assert flags(dict(q, prev_failed=True), "2024-08-30", "2024-08-23") == "BCD"
    assert flags(dict(q, extra=["year"]), "2024-08-30", "2024-08-23") == "BC"
    assert flags(dict(q, reject=["month"]), "2024-08-30", "2024-08-23") == "B"


def test_recompute_after_removing_a_peer():
    prior = [{"source": "GJ", "code": "w"}]
    rows = {k: [None, None, 5, None, k + 1] for k in range(6)}
    reports = [{"code": "w", "cities": rows}]
    allow = {"w": {k: "PBCD" if k < 4 else "BCD" if k == 4 else "B" for k in rows}}
    assert not recast(prior, reports, allow, "P")[0]["votes"]
    assert recast(prior, reports, allow, "C")[0]["votes"][2] == [1, 0]
    assert not admissible({"old": "w", "now": "w"}, allow, 4, "P")
