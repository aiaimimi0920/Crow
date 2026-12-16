from scripts.analysis.city_resale_ceiling import ballot, band, protect


def test_exclude_self_and_count_flat_votes():
    before = {"x": (-1, -1), "a": (1, 0), "b": (0, 0), "c": (1, 1)}
    after = {**before, "x": (1, 1)}
    q = ballot(before, after, "x", 1)
    assert q == (3, 2, 2, 1, 1)
    p = protect(q, 1)
    assert p["B"] and p["H"] and p["A"] and not p["M"] and not p["C"]
    assert not protect((4, 2, 2, 2, 2), 1)["B"]


def test_delete_one_vote_rejects_offsetting_changes():
    before = {"x": (1, 1), "a": (1, 1), "b": (-1, -1)}
    after = {"x": (-1, -1), "a": (-1, -1), "b": (1, 1)}
    assert ballot(before, after, "x", -1) is None
    assert protect((5, 4, 3, 3, 3), -1)["C"]


def test_band_is_only_a_label_partition():
    assert [band({"observed_pct": v}) for v in [-1, -0.999, 0.99, 1]] == [
        "fall",
        "small",
        "small",
        "rise",
    ]
