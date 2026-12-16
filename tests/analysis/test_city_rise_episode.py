from scripts.analysis.run_city_rise_episode import events, orderings, schedule, score


def test_overlap_transitive_and_exact_gap():
    ws = [
        {
            "cities": {
                "北京": {
                    "forecast_sign": {"X": -1},
                    "observed_sign": 1 if i in (0, 5, 10, 16) else -1,
                }
            }
        }
        for i in range(17)
    ]
    groups = events(ws)
    assert groups == [("北京", [0, 5, 10]), ("北京", [16])]
    result = score(groups, [["北京"] if i in (1, 5, 10, 16) else [] for i in range(17)])
    assert result["all"] == {
        "events": 2,
        "first": 1,
        "any": 2,
        "hits": 3,
        "repeats": 1,
        "missed_months": 4,
    }
    assert result["budget"] == 4 and result["false"] == 1


def test_refill_only_uses_earlier_selections():
    ranking = list("ABCDEF")
    picks = schedule([ranking] * 8, 6)
    assert picks == [ranking[:5], ["F"], [], [], [], [], ranking[:5], ["F"]]
    assert schedule([ranking] * 8, 1) == [ranking[:5]] * 8


def test_ordering_invariant_to_labels_and_city_order():
    cells = {
        k: {
            "forecast_sign": {"X": -1},
            "forecast_pct": {"X": -1.0},
            "speeds": [-2.0, 1.0],
        }
        for k in "ABCDEF"
    }
    before = orderings({"origin": "2024-12-12", "cities": cells})
    after = orderings(
        {
            "origin": "2024-12-12",
            "cities": {k: {**cells[k], "observed_sign": 1} for k in reversed(cells)},
        }
    )
    assert before == after and len({tuple(v) for v in after.values()}) == 1
    labels = score([("北京", [142])], [[] for _ in range(147)])
    assert labels["last"]["events"] == labels["weak"]["events"] == 1
