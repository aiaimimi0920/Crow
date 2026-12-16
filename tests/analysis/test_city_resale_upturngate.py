from scripts.analysis.city_resale_upturngate import decision, review, whole


def test_cutoff_never_breaks_a_tie():
    ranks = {"a": [4], "b": [3], "c": [3], "d": [1]}
    assert whole(ranks, 0, 2) == {"a"}
    assert whole(ranks, 0, 16) == set()
    ranks["b"] = [4]
    assert whole(ranks, 0, 2) == {"a", "b"}


def test_strict_rounding_and_short_confirmation():
    a = [991, 989, 992, 993]
    b = [990, 990, 991, 994]
    flags, tag = decision(True, False, True, a, b)
    assert tag == "11" and flags["B"] and not flags["R"] and not flags["P"]
    flags, tag = decision(True, True, True, [992, 990, 990, 993], b)
    assert tag == "01" and not flags["B"] and flags["H"]
    flags, _ = decision(False, True, True, b, b)
    assert not flags["B"] and flags["P"] and flags["Y"]


def test_compare_same_month_slots_before_pooling():
    def case(y, tag):
        f = {"D": -1, "A": 1, "B": 1 if tag == "11" else -1}
        return {
            "confirmation": tag,
            "forecast_sign": f,
            "forecast_pct": f,
            "observed_sign": y,
            "observed_pct": y,
        }

    rows = [
        {"cities": {"北京": case(1, "11"), "深圳": case(-1, "10")}},
        {"cities": {"天津": case(1, "11")}},
    ]
    s = review(rows, set())
    assert s["expected"] == "1" and s["chosen"]["net"] == s["large"] == 2
    assert review(rows, {"北京"})["chosen"]["net"] == 1
