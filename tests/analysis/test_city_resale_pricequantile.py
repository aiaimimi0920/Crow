from scripts.analysis import city_resale_pricequantile as model


def test_rounding_or_ranks_that_straddle_boundary_stay_unresolved():
    col = [996, 999, 1000, 1004]
    assert [model.assignment(v, col, 2, 1) for v in col] == [-1, 0, 0, 1]
    assert [model.assignment(v, col, 2, 0) for v in col] == [-1, -1, 1, 1]
    assert [model.assignment(v, col, 4, 1) for v in col] == [-1] * 4


def test_two_prices_and_flat_exclusion():
    cities = {k: {"forecast_sign": {"B": v, "N": v}} for k, v in enumerate([-1, 1, 0])}
    flags = model.classify(cities, {0: (1004, 1001), 1: (996, 995), 2: (998, 998)})
    assert flags[0]["B"] and flags[1]["B"] and flags[0]["H"] and 2 not in flags
    flags = model.classify(cities, {0: (1004, 995), 1: (996, 1001), 2: (998, 998)})
    assert flags[0]["Y"] and not flags[0]["B"]


def test_reversal_gain_sign_in_both_directions():
    rows = [
        {
            "cities": {
                0: {
                    "prior": False,
                    "ticks": (1001, 998),
                    "observed_pct": -2,
                    "observed_sign": -1,
                    "forecast_sign": {"A": 1},
                },
                1: {
                    "prior": False,
                    "ticks": (999, 1001),
                    "observed_pct": 3,
                    "observed_sign": 1,
                    "forecast_sign": {"A": -1},
                },
            }
        }
    ]
    scores = model.ranking(rows)
    assert scores["disagree"]["new"]["mean"] == "1"
    assert scores["remaining"]["used"]["mean"] == "-1"
