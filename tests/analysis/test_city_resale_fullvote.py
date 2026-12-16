import pytest

from scripts.analysis.city_resale_fullvote import assign, replay


def choices(local, remote, n=None):
    calls = {
        i: (n if i == 0 and n is not None else l, l)
        for i, l in enumerate(local + remote)
    }
    return assign(calls, list(range(len(local))), list(range(len(local), len(calls))))[
        0
    ]["forecast_pct"]


def test_strict_external_veto_and_singleton():
    f = choices([2, -1, -1], [-1, -1], -1)
    assert all(f[k] == -1 for k in "PAMSCJ")
    assert all(f[k] == 1 for k in "HDBE") and f["U"] == 2


def test_another_ally_and_no_baseline_dissent():
    f = choices([-2, -1, 1, 1], [1, 1])
    assert f["P"] == 1 and f["C"] == f["S"] == -2


def test_zero_breaks_external_unanimity():
    f = choices([2, -1, -1], [-1, 0, -1])
    assert f["A"] == f["P"] == 2 and f["M"] == -1


def test_zero_not_excluded_from_majority():
    f = choices([2, -1, 0], [-1, -1])
    assert f["A"] == -1 and f["P"] == 2


def test_external_and_local_centers_not_interchanged():
    f = choices([-1, -2, -3], [-4, -6])
    assert f["U"] == f["J"] == f["H"] == -3
    assert f["B"] == f["E"] == -1.5 and f["P"] == f["D"] == -1


def test_no_market_and_stronger_forecast():
    assert set(choices([1, 1], []).values()) == {1}
    f = choices([4, 8], [1, 2])
    assert f["H"] == 4 and f["E"] == 5


def test_disjoint_markets():
    with pytest.raises(ValueError, match="disjoint"):
        replay({"groups": {"joint": list(range(52)), "market16": list(range(16))}})
