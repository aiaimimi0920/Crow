from scripts.analysis.city_resale_mixswitch import matching, rank_test, summarize_pairs


def test_get_market_from_verified_volume_receipt(monkeypatch):
    from scripts.analysis import run_city_resale_mixswitch as runner

    def verified(path, digest):
        assert path.name == runner.VOLUME and digest == "pinned"
        return b'{"market":{"2023-07-12":{}}}'

    monkeypatch.setattr(runner, "_verified", verified)
    monkeypatch.setattr(runner, "turnover", lambda volume: volume["market"])
    assert runner.inputs_for({"inputs": {runner.VOLUME: "pinned"}}) == {
        "2023-07-12": {}
    }


def test_both_ends_must_be_unique_and_dimensions_joint():
    v = {
        "a": {"mix": (4, 4), "price": (3, 4)},
        "b": {"mix": (1, 1), "price": (2, 2)},
        "c": {"mix": (2, 2), "price": (3, 3)},
    }
    s = {"a": -1, "b": 1, "c": 1}
    assert matching(v, s, ("mix",)) == {}
    assert matching(v, s, ("mix", "price")) == {"a": "b"}
    s["c"] = -1
    assert matching(v, s, ("mix", "price")) == {}


def test_each_winner_equal_weight_and_one_sided_excluded():
    cases = [
        ("x", "a", "b", "a", 1),
        ("y", "a", "b", "a", 1),
        ("y", "a", "b", "b", -1),
        ("z", "b", "c", "b", 1),
    ]
    q = summarize_pairs(cases)
    assert q["n"] == 4 and q["score"] == 2 / 3
    assert q["balanced_pairs"] == 1 and q["balanced"] == 0
    assert summarize_pairs(cases[:2])["balanced"] is None


def test_all_down_is_not_sign_discrimination():
    def item(y, s):
        return {
            "observed_pct": y,
            "observed_sign": 1 if y > 0 else -1,
            "forecast_sign": {"A": s},
            "activity": dict.fromkeys(("mix", "price", "resale"), (y, y)),
        }

    w = {
        "origin": "2025-06-12",
        "cities": {"x": item(-2, -1), "y": item(-1, -1), "z": item(3, 1)},
    }
    q = rank_test([w])
    assert q["split_mix"]["n"] == 2 and q["down_mix"]["n"] == 1
    assert q["trade_mix"]["n"] == 2 and "miss_mix" not in q
    assert q["drop_city"]["z"] is None and q["drop_month"][w["origin"]] is None
