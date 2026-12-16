"""Regression for calendar blocks, support, and overlapping target exclusions."""

from scripts.analysis.city_resale_bankphase import audit, select


def test_blocks_and_missing_trajectories():
    days = list(range(36))
    counts = {i: (4, 7) if i < 27 else (4,) for i in days}
    assert select(days, counts, (4, 7), "P") == ([], "short")
    assert select(days, counts, (4, 7), "B") == (
        [11, 10, 9, 8, 23, 22, 21, 20, 35, 34, 33, 32],
        "ok",
    )
    assert select(days, counts, (4, 7), "C") == (list(range(26, 14, -1)), "ok")


def test_support_in_both_dimensions():
    days = list(range(36))
    rows = dict.fromkeys(days, (4, 7))
    assert select(days, rows, (4, 6), "P")[1] == "lag"
    assert select(days, rows, (5, 7), "C")[1] == "now"
    assert select(days, rows, (4, 7), "P")[1] == "ok"


def test_overlap_edges():
    rows = [
        {"origin": t, "net": -1, "actions": "D", "votes": {"P": "risk"}}
        for t in ("2018-07", "2018-08", "2019-01", "2020-05", "2020-06")
    ]
    x = audit(rows)
    assert x["outside"]["removed"]["risk"] == 2
    assert x["2019"]["removed"]["net"] == -1
