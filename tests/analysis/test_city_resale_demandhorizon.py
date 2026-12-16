from scripts.analysis import city_resale_demandhorizon as model


def test_volume_rank_requires_both_margins_and_two_rivals():
    g = {"甲": (3, 5, 1001, 999), "乙": (1, 2, 998, 998)}
    assert not model.flags(g, "甲")["B"]
    g["丙"] = (2, 2, 997, 998)
    assert not model.flags(g, "甲")["B"]
    g["丙"] = (1, 3, 997, 998)
    assert model.flags(g, "甲")["B"] and not model.flags(g, "甲")["P"]


def test_disagreement_and_nonoverlapping_signs():
    g = {"甲": (3, 5, 1001, 996), "乙": (1, 2, 998, 998)}
    p = model.tally(g, {"甲": 1001, "乙": 999}, 1000, False)
    assert p["opposite"] == p["contrary"] == [1]
    assert p["used"] == [-1] and p["volume"] == [1]
    z = model.tally(g, {"甲": 999, "乙": 998}, 1000, True)
    assert z == {"all": [1]}


def test_months_not_pairs_have_equal_weight():
    assert model.summarize([[1], [-1, -1, 1]]) == {
        "months": 2,
        "pairs": 4,
        "mean": "1/3",
        "drop": "-1/3",
    }
    assert not model.qualifies({"full": {"volume": {"mean": "1"}}})
