from scripts.analysis.city_resale_shockbreadth import compare, decide, summary


def test_minimum_and_dissent():
    f = {"D": -2, "N": -1}
    own = (-1, 0, False)
    peers = [(1, 1, False)] * 3
    assert decide(f, own, peers[:2], 1002)["B"] == -2
    assert decide(f, own, peers + [(-1, -1, False)], 1002)["B"] == -2
    p = decide(f, own, peers + [(-1, 0, False)] * 3, 1002)
    assert p["R"] == p["H"] == p["P"] == p["B"] == 1 and p["Y"] == -2
    assert decide(f, (-1, -1, False), peers, 1002)["B"] == -2
    assert decide(f, (-1, -1, False), peers, 1002)["A"] == 1


def test_only_confirmed_votes_for_main_arm():
    p = decide(
        {"D": 1, "N": 1}, (1, 0, False), [(-1, -1, True)] * 3 + [(-1, 1, False)], 1000
    )
    assert p["B"] == p["Y"] == -0.5
    assert p["C"] == p["H"] == p["P"] == 1


def test_matched_ties_and_precision():
    def city(d, y):
        return {
            "forecast_pct": {"D": d},
            "forecast_sign": {"D": 1},
            "observed_pct": y,
            "observed_sign": y,
        }

    wide, close = compare(city(2, 1), [city(1, 1), city(3 + 1e-12, -1), city(4, -1)])
    assert close[0] == 0.5 and wide[0] > close[0]
    r = summary(
        [("2023-01", 1, 0), ("2023-01", 1, 0), ("2024-01", 0, 1), ("2025-01", -1, 3)]
    )
    assert r["net"] == 1 and r["monthly"] == 0 and r["without_two"] == -1
    assert not summary([])
