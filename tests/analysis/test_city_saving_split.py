import pytest

from scripts.analysis.run_city_saving_split import decide, split


def example() -> dict:
    pool = {str(j): (j, 50 - j, j - 25, 0, False) for j in range(51)}
    pool["a"] = (24, 26, 1, -1, True)
    return pool


def test_strict_groups_ignore_center_and_exclude_target() -> None:
    p = example()
    assert split(p, "a", 0) == (True, True, False)
    assert split(p, "a", 1) == (False, False, True)
    p["a"] = (25, 25, 1, -1, True)
    assert not split(p, "a", 0)[0]
    for j in range(25):
        p[str(j)] = (25, 0, -1, 0, True)
    assert split(p, "a", 0) == (False, False, False)
    del p["25"]
    with pytest.raises(ValueError, match="51"):
        split(p, "a", 1)


def test_laggard_and_saving_gate() -> None:
    f = dict.fromkeys("UQTDZB", 1.0)
    old = {**f, "X": 1.0, "N": 1.0}
    p = example()
    both = {"saving": -1, "loan": -1}
    row = decide(f, old, "a", p, both)
    assert row["forecast_pct"]["B"] == -0.5
    assert row["variants"] == [True, True, False, True, False]
    loan = decide(f, old, "a", p, {**both, "saving": 0})
    assert loan["forecast_pct"]["B"] == 1 and loan["variants"][1]
    p["a"] = (27, 20, 1, -1, True)
    high = decide(f, old, "a", p, both)
    assert high["forecast_pct"]["B"] == 1 and high["forecast_pct"]["M"] == -0.5


def test_price_missing_and_prior_warning_are_not_new_calls() -> None:
    f = dict.fromkeys("UQTDZB", 1.0)
    old = {**f, "X": 1.0, "N": -0.5}
    for group in ({}, example()):
        row = decide(f, old, "a", group, {"saving": -1, "loan": -1})
        assert not any(row["variants"])
        assert row["forecast_pct"]["B"] == row["forecast_pct"]["N"] == -0.5
