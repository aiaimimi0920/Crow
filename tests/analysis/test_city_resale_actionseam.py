from itertools import product

import pytest

from scripts.analysis.city_resale_actionseam import attribute, indexed, panel
from scripts.analysis.run_city_resale_actionseam import verify_replay


def test_serialized_replay_preserves_numeric_types_and_exact_scores():
    verify_replay({"scores": (1, 0.5)}, {"scores": [1, 0.5]})
    for changed in ([True, 0.5], [1, 0.5000000000000001]):
        with pytest.raises(ValueError, match="different"):
            verify_replay({"scores": changed}, {"scores": [1, 0.5]})


def score(b, h=0.25):
    return {"B": b, "H": h}


def test_crossing_attribution_distinguishes_common_and_local():
    same = [999] * 7
    a = score(0.5)
    _, common = attribute(same, (1, 1), (a, score(0.75, 0.5)), "B")
    _, local = attribute(same, (1, 1), (a, score(0.75)), "B")
    assert common["switch"] == common["common"] == local["local"] == 1
    assert common["local"] == local["common"] == 0


def test_endpoint_shift_and_direction_are_additive_even_with_ties():
    for a, b, i, j, u, v in product(
        (1, -1), (1, -1), (0, 1), (0, 1), (999, 1000, 1001), (999, 1000, 1001)
    ):
        (early, late), x = attribute(
            [u] + [1000] * 5 + [v], (a, b), (score(i), score(j)), "B"
        )
        assert x["early"] == -i * a * early and x["late"] == -j * b * late
        assert x["late"] - x["early"] == sum(
            x[k] for k in ("base", "exit", "entry", "local", "common")
        )


def test_duplicate_and_one_sided_actions():
    row = ["2020-02-12", "x", "2020-01", "2020-02-15", 1, score(1)]
    calls = {("2020-02-12", "x"): (1, -1)}
    e = indexed([row], calls, 1)
    report = panel(e, {}, {}, "B")
    assert report["early_only"] == {"n": 1, "actions": 1, "net": 1}
    with pytest.raises(ValueError, match="clock"):
        indexed([row, row], calls, 1)
    with pytest.raises(ValueError, match="clock"):
        indexed([row], calls, 2)
