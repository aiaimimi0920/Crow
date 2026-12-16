from scripts.analysis.city_resale_brokerlead import action, audit


def test_complementary_arms():
    q = {"relative": [3, 1, -1], "own": [2, 1, -2]}
    assert action("北京", -1, 1001, q) is None
    assert action("武汉", 0, 1000, q) is None
    assert action("北京", -1, 1000, q) == {
        "actions": "PBC",
        "relative": 3,
        "own": 1,
        "last": -1,
    }
    assert action("武汉", -1, 999, q)["actions"] == "C"
    assert action("宜昌", -1, 999, q)["actions"] == "D"
    q["own"] = [-1, 0, 1]
    assert action("北京", -1, 999, q)["actions"] == "B"
    assert action("武汉", -1, 999, q) is None


def test_witness_requires_one_to_one_and_same_side():
    groups = {"primary": ["北京"], "other48": [], "market16": []}
    tape = []
    for i, (h, y) in enumerate([(1, -1), (1, -1), (1, 1), (-1, -1)]):
        tape.append(
            {
                "origin": f"2019-0{i + 1}-12",
                "rows": {
                    "北京": {"relative": 1, "own": 1, "last": 0, "actions": "PBC"}
                },
                "cities": {"北京": {"forecast_sign": {"A": h}, "observed_sign": y}},
            }
        )
    data = audit(tape, groups)["beijing"]
    assert data["net"] == data["without_2019"] == 0
    assert data["proof"]["max_net"] == 1
    assert len(data["proof"]["pairs"]) == 1
