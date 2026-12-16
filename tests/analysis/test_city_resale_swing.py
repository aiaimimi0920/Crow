from scripts.analysis.city_resale_swing import structure, turns


def test_flat_month_moves_confirmation_to_end_of_plateau():
    assert turns([1000, 1010, 1000, 990, 1000, 1010, 1000]) == (1, [3, 5])
    assert structure([1010, 1000, 990], -1) is None
    assert structure([1010, 990, 1010], -1) is None
    assert structure([1010, 990, 1010], 0) is None


def test_lower_peaks_lower_troughs_no_recovery():
    v = [1010, 980, 1010, 980, 1005]
    r = structure(v, 1)
    assert all(r["flags"].values())
    assert r["gap"] == -1 and r["age"] == 1
    assert not structure(v + [1020], 1)["flags"]["B"]
    assert not structure(v[1:], 1)["flags"]["B"]


def test_bearish_mirror_and_one_grid_uncertainty():
    assert all(structure([990, 1020, 990, 1020, 995], -1)["flags"].values())
    r = structure([1010, 990, 1010, 990, 1010], 1)
    assert r["flags"]["B"] and not r["flags"]["R"]
    assert not structure([1010, 990, 1020, 980, 1005], 1)["flags"]["H"]


def test_veto_requires_both_sides():
    r = structure([1010, 980, 1010, 995, 1001], 1)
    assert r["flags"]["H"] and not r["flags"]["V"] and not r["flags"]["B"]
