from scripts.analysis.city_weekly_turnover import CITIES
from scripts.analysis.run_city_resale_mix import audit, signals


def test_both_annual_and_weekly_split_are_required():
    res = {"week": 20, "year": -5}
    assert signals(-1, res, {"week": 0, "year": -6}, True)["B"]
    assert signals(-1, res, {"week": 0, "year": -5}, True) == {
        "B": False,
        "M": True,
        "N": False,
    }
    assert not signals(-1, res, {"week": 1, "year": -8}, True)["B"]
    assert signals(1, {"week": -2, "year": 2}, {"week": 1, "year": 3}, False) == {
        "B": False,
        "M": False,
        "N": True,
    }


def test_permutations_hold_the_panel_fixed_and_deduplicate():
    def row(t):
        return {
            "origin": t,
            "cities": {
                k: {
                    "now": {"week": 1, "year": 2},
                    "old": {"week": 0 if i == 0 else 1, "year": 1},
                    "slow": i == 0,
                    "forecast_sign": {"B": 1 if i == 0 else -1, "D": -1, "X": -1},
                    "forecast_pct": {"B": 1 if i == 0 else -1, "X": -1},
                    "observed_sign": 1,
                    "observed_pct": 1,
                }
                for i, k in enumerate(CITIES)
            },
        }

    ws = [row("2023-01-12"), row("2023-06-12"), row("2023-07-12")]
    ws[1]["cities"][CITIES[-1]]["old"] = None
    g = audit(ws)
    assert g["complete"] == g["original"] == g["first"]["n"] == 2
    assert g["permutations"] == {0: 265}
