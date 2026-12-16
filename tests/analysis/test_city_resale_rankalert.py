from scripts.analysis.city_resale_rankalert import count, overlay, replay, select


def test_review_quota_preserves_sign_and_resolves_ties_by_name():
    fields = {k: (-1, -2, 0, 0) for k in reversed("abcdefghijk")}
    fields.update({"x": (1, 0, 1, 1), "y": (0, 0, 0, 0)})
    (group,) = select(fields)
    assert group["n"] == 2 and group["choices"]["D"]["selected"] == ["a", "b"]
    z = count([group], {"a", "c", "x"}, [set()] * 6, {"a", "c"})
    assert (z["all_D"], z["all_D_min"], z["all_D_max"]) == (1, 0, 2)
    assert z["all_random"] == 4 / 11
    assert (z["all"], z["up_D"], z["down_D"]) == (3, 1, 0)


def test_top_score_uses_contrary_direction_and_keeps_fixed_tie_winner():
    fields = {
        "a": (1, 0, 0, 0.7),
        "b": (1, 0, 0, -0.7),
        "c": (-1, 0, 0, 0.1),
        "d": (-1, 0, 0, 0.9),
    }
    neg, pos = select(fields)
    assert neg["choices"]["D"]["selected"] == ["d"]
    assert pos["choices"]["D"]["selected"] == ["b"]
    assert overlay(-2, [0, 1, 0], True) == -2
    assert overlay(-2, [0, 1, -1], True) == -2
    assert overlay(-2, [0, 1, 3], False) == -2
    assert overlay(-2, [0, 1, 3], True) == 1


def test_scorer_separates_new_events_from_repeats_and_includes_cold_period():
    def row(y, raw):
        return {
            "forecast_pct": {"L": -1, "C": -1, "N": -1},
            "raw": raw,
            "observed_sign": y,
            "observed_pct": y,
        }

    def run(hits):
        return replay(
            [
                {
                    "origin": str(i),
                    "fit": {"months": 36 if i >= 6 else 0},
                    "cities": {
                        "a": row(
                            1 if i in hits else -1, [0, 0.9, 0.5] if i >= 6 else None
                        ),
                        "b": row(-1, [0, 0.1, 0.2] if i >= 6 else None),
                    },
                }
                for i in range(10)
            ],
            "ab",
        )

    seq = run({0, 6, 7, 9})
    assert [w["counts"]["first_D"] for w in seq[6:]] == [1, 0, 0, 1]
    assert [w["counts"]["fresh_D"] for w in seq[6:]] == [0, 0, 0, 0]
    assert run({6})[6]["counts"]["fresh_D"] == 1
    other = run(set())
    assert [w["plan"] for w in seq] == [w["plan"] for w in other]
    for a, b in zip(seq, other, strict=True):
        assert a["cities"]["a"]["forecast_pct"] == b["cities"]["a"]["forecast_pct"]
