from scripts.analysis.run_city_search_change import consecutive, qualifies, watch


def test_intersection_minimum_and_no_gap_filling():
    old = {str(i): {"g_bp": i, "l_bp": -i} for i in range(33)}
    new = {str(i): {"g_bp": -i, "l_bp": i} for i in range(1, 34)}
    reports = {"2025-01-12": old, "2025-03-12": new}
    assert consecutive(reports) == {}
    reports["2025-02-12"] = old
    change, level = consecutive(reports)["2025-03-12"]["32"]
    assert change == {
        "g_bp": -64,
        "l_bp": 64,
        "g_votes": 0,
        "l_votes": 62,
        "possible": 62,
    }
    assert level["g_bp"] == -32
    del new["1"]
    assert "2025-03-12" not in consecutive(reports)


def test_ties_exclusions_and_no_outcome_based_order():
    def cell(i):
        return {
            "forecast_pct": {"X": -i},
            "forecast_sign": {"X": -1 if i else 0},
            "observed_sign": 1 if i == 2 else -1,
            "pressure": {"g_votes": 3, "l_votes": 3},
            "level": {"g_votes": i, "l_votes": i},
        }

    cs = {str(i): cell(i) for i in reversed(range(9))}
    r = watch(cs, ())
    assert r["n"] == 8 and r["lists"]["change"]["cities"] == ["1", "2"]
    assert r["lists"]["change"]["auc"] == 0.5
    assert r["lists"]["level"]["cities"] == ["8", "7"]
    assert r["lists"]["mild"]["caught"] == 1
    assert not qualifies(dict.fromkeys(["2025-12-12", "2026-03-12"], r))
    cs["2"]["observed_sign"] = -1
    assert watch(cs, ("1",))["lists"]["change"]["cities"] == ["2"]
    assert watch(cs, ())["lists"]["change"]["auc"] is None
