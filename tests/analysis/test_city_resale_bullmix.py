from scripts.analysis.city_resale_bullmix import actions, calendar


def test_missing_pool_not_a_no_vote():
    assert actions([[3, 2], [1, 1]]) == "PBC"
    assert actions([[3, 3], [2, 1]]) == "BC"
    assert actions([[0, 0], [1, 1]]) == "BC"
    assert actions([[0, 0], [1, 0]]) == "C"
    assert actions([[3, 0], [1, 0]]) == "CD"


def test_calendar_equal_weights_only_with_overlap():
    def row(t, n, y):
        return {"origin": t, "span": n, "net": y, "adverse": y}

    data = (
        [row("a", 1, 1), row("a", 1, 1), row("b", 6, -1)],
        [row("a", 6, 1), row("b", 1, -1), row("c", 1, 1)],
    )
    a, b = calendar(data, False)["scores"]
    assert a["inside"] == [3, 1, 1] and a["mean"] == b["mean"] == 0
    assert b["outside"] == [1, 1, 1]
    assert calendar(data, True)["scores"][0]["mean"] is None
