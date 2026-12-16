from scripts.analysis.city_resale_pathfork import match, target


def test_strict_opposition_requires_majority_and_same_sign():
    def row(a, n):
        return {"a": a, "P": n, "B": n, "C": 0, "D": 0}

    data = {"x": row(1, -1), "y": row(1.1, 1), "z": row(0.9, 0), "w": row(-1, 1)}
    assert match(data)[0]["x"] == {"actions": "", "peers": ["y", "z"]}
    data["z"]["P"] = 1
    moves, pairs = match(data)
    assert moves["x"]["actions"] == "P"
    assert len(pairs) == 2 and "w" not in moves


def test_different_targets_even_when_the_price_table_is_shared():
    assert len(target("2022-06") & target("2022-07")) == 5
    assert target("2022-06").isdisjoint(target("2022-12"))
    assert not target("2022-07").isdisjoint(target("2022-12"))
