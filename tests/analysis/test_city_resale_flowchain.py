from collections import defaultdict

from scripts.analysis.city_resale_flowchain import apply, learn, support, veto


def cell(tag="old", y=1):
    p = dict.fromkeys("UND", -1) | dict.fromkeys("BPCY", 1)
    return {
        "forecast_pct": p,
        "forecast_sign": p,
        "observed_pct": y,
        "observed_sign": y,
        "source": "hold",
        "ballot": tag,
    }


def test_only_mature_distinct_training_months_outside_target_group():
    ids = {"a": "1", "b": "1", "c": "2", "d": "external"}
    hist = {k: defaultdict(list) for k in set(ids.values())}
    for _ in range(3):
        learn(
            hist,
            {"a": cell(), "b": cell(), "c": cell("mixed"), "d": cell(y=-1)},
            ids,
            {"1", "2"},
        )
    assert apply(cell(), hist["1"])["support"] == ["hold/old", 0, False, 3, True]
    assert apply(cell(), hist["2"])["support"] == ["hold/old", 3, True, 3, True]
    assert hist["external"]["pool"] == [(1, -2)] * 3


def test_magnitude_or_cold_start_can_block_positive_net():
    assert support([(1, -1)] * 2) == [2, False]
    assert support([(1, 1)] * 3) == [3, False]
    assert support([(1, 0), (-1, 0), (0, 0)]) == [3, False]
    assert support([(1, 0)] * 3) == [3, True]


def test_missing_does_not_count_as_veto():
    c = cell("new")
    c["forecast_pct"] = {**c["forecast_pct"], "C": -1, "B": -1, "Y": -1}
    missing = cell("missing")
    missing["forecast_pct"] = {**missing["forecast_pct"], "C": -1, "B": -1}
    rows = [
        {
            "origin": "2021-07-12",
            "cities": {k: apply(x, {}) for k, x in enumerate((c, missing))},
        }
    ]
    a = veto(rows)
    assert a["months"] == 1 and a["veto"]["all"]["net"] == -1
    assert "other_month" not in a["veto"]
