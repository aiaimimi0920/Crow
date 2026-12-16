from scripts.analysis.city_resale_baseweek import compatible, decide, paired


def test_double_count_and_rounding():
    assert compatible((200, 100), (100, 0), (300, 50))
    assert not compatible((200, 100), (100, 0), (300, 67))
    assert compatible((200, 100), (100, 0), (301, 50))
    assert not compatible((200, 100), (100, 0), (302, 50))
    assert compatible((100, 0), (100, 0), (200, 1))
    assert not compatible((100, -100), (100, 0), (200, -99))


def test_rebuild_pool_before_ranking():
    def row(x, y, ok=True):
        return {"rates": [x, y], "aligned": ok}

    pool = {"a": row(11, 14), "b": row(5, 11), "c": row(-3, 4), "d": row(21, 26, False)}
    assert decide(pool, -1) == {"a": "PCD", "b": "D", "c": "", "d": "B"}
    pool["a"] = row(6, 14)
    assert decide(pool, -1)["a"] == "CD"
    pool["c"] = row(-3, 4, False)
    assert decide(pool, -1)["a"] == "D"
    assert (
        decide({"a": row(-9, -12), "b": row(-5, -6), "c": row(1, 1)}, 1)["a"] == "PBCD"
    )


def test_month_groups_not_pair_weighted():
    def event(t, wrong, x):
        return {
            "origin": t,
            "code": t,
            "h": -1,
            "safe": not wrong,
            "adverse": 1 if wrong else -1,
            "size": 1,
            "rates": [x, x],
            "aligned": True,
        }

    rows = [
        event("a", True, 10),
        event("a", False, 1),
        event("a", False, 2),
        event("b", True, 0),
        event("b", False, 5),
    ]
    q = paired(rows)
    assert q["n"] == 3
    assert q["rank"][2] == {"wins": 2, "losses": 1, "edge": 0}
