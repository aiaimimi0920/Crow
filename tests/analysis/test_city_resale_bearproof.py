from scripts.analysis.city_resale_bearproof import (
    ballot,
    choice,
    eligible,
    split,
    thresholds,
)

O = {"state": "ok", "monthly": [0, 1, -1, 0], "joint": [0, 1, -1, -1]}


def test_strict_majority_and_alternative_nominal():
    assert choice(O, 1, 25, 51, -1) == "AD"
    assert choice(O, 1, 26, 51, -1) == "PABC"
    assert choice(O, 1, 8, 15, 0) == "PAC"
    assert choice(O, 1, 7, 14, 1) == "AD"
    assert choice({**O, "joint": [0, 1, -1, 0]}, 1, 8, 15, -1) == "BC"


def test_retain_down_flat_and_conflict():
    assert choice(O, -1, 51, 51, -1) == choice(O, 0, 51, 51, -1) == ""
    assert choice({"state": "conflict"}, 1, 51, 51, -1) == ""
    assert choice({**O, "monthly": [0, 1, 0, -1]}, 1, 51, 51, -1) == ""


def test_disjoint_ballots_and_unknowns():
    cs = {k: {"evidence": O if k in "abc" else {"state": "short"}} for k in "abcdef"}
    b = ballot(cs, {"joint": "abde", "market16": "cf"})
    assert b == {
        "a": (1, 3),
        "b": (1, 3),
        "c": (0, 1),
        "d": (2, 3),
        "e": (2, 3),
        "f": (1, 1),
    }


def test_threshold_does_not_select_an_individual_city():
    def row(y, v):
        f = {"J": 1, "A": -1, "P": -1 if v >= 26 else 1, "B": 1}
        return {
            "forecast_pct": f,
            "forecast_sign": f,
            "observed_pct": y,
            "observed_sign": y,
            "ballot": {"bears": v},
        }

    seq = [
        {
            "origin": "2019-08-12",
            "reference_month": "2019-06",
            "cities": {"a": row(-1, 26), "b": row(1, 26), "c": row(-1, 25)},
        }
    ]
    grid = thresholds(seq, "abc")
    assert len(grid) == 53 and eligible(grid[25]) and not eligible(grid[26])
    assert grid[52]["all"] == (0, None)
    assert split(seq, "abc")["subsets"]["P"]["net"] == 0


def test_recent_or_mae_failure_blocks_eligibility():
    assert not eligible({"all": (1, 0), "recent": (-1, -1)})
    assert not eligible({"all": (1, 0.01), "recent": (1, 0)})
    assert eligible({"all": (1, -1), "recent": (0, None)})
