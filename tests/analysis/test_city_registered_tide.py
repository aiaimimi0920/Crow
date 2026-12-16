from scripts.analysis.run_city_registered_tide import decide, rolls


def call(n: float = -1, turn: bool = True) -> dict:
    return {
        "forecast_pct": {"N": n, "I": n / 2, "price_only": -n / 2 if turn else n},
        "forecast_sign": {"N": 1 if n > 0 else -1},
        "flip": False,
        "observed_pct": 1,
        "observed_sign": 1,
    }


def test_majority_and_robustness_are_strict() -> None:
    v = {"n": 5, "down": 3, "last": 4, "up": 0, "local": 2}
    q = decide(call(1), v)["forecast_pct"]
    assert q["B"] == q["M"] == -0.5 and q["omit"] == q["raw"] == 1
    assert decide(call(1), {**v, "n": 6})["forecast_pct"]["B"] == 1
    assert decide(call(1), {**v, "down": 4})["forecast_pct"]["omit"] == -0.5
    assert decide(call(1), {})["forecast_pct"]["M"] == 1
    assert decide(call(1, False), v)["forecast_pct"]["A"] == -0.5
    assert decide(call(), {**v, "up": 3})["forecast_pct"]["W"] == 0.5


def test_history_is_past_only_and_excludes_whole_target_group() -> None:
    groups = {"a": "wide", "b": "wide", "c": "fresh", "d": "primary", "e": "external"}
    ws = []
    quotes = []
    for i in range(7):
        t = f"2023-0{i + 1}-12"
        ws.append(
            {
                "origin": t,
                "issued_on": t,
                "cities": {
                    k: call(1 if k in ("a", "b") or i == 6 else -1) for k in groups
                },
            }
        )
        quotes.append(
            {
                "origin": t,
                "cities": {k: {"ticks": [990, 1000, 1000, 1010]} for k in groups},
            }
        )
    v = rolls(ws, quotes, groups, "I")
    assert len(v) == 2
    prev, latest = v.values()
    assert prev["wide"] == {"n": 1, "down": 1, "up": 0, "local": 1, "last": 1}
    assert prev["primary"]["n"] == 3 and prev["primary"]["up"] == 2
    assert latest["wide"]["down"] == 0 and latest["wide"]["local"] == 1
