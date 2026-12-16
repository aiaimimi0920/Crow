from dataclasses import replace

import numpy as np
import pytest

from scripts.analysis.city_resale_localrank import adjust, fit, predictors, sample
from scripts.analysis.run_city_resale_localrank import ordering
from src.analysis.six_month.contracts import HOLDOUT_CITIES


def test_midrank_uses_donors_only_and_is_invariant_to_common_translation():
    fields = {k: [v] * 5 for k, v in zip("abcd", (1, 1, 4, -90), strict=True)}
    x, anchor = predictors(fields, "abc")
    np.testing.assert_allclose(anchor, [1, 2])
    np.testing.assert_allclose(x["d"], -1)
    np.testing.assert_allclose(x["a"], -1 / 3)
    np.testing.assert_allclose(x["c"], 2 / 3)
    fields["d"] = [900] * 5
    z, _ = predictors({k: np.array(v) + 10 for k, v in fields.items()}, "abc")
    for k in "abc":
        np.testing.assert_equal(x[k], z[k])
    with pytest.raises(ValueError, match="invalid ranking"):
        predictors({**fields, next(iter(HOLDOUT_CITIES)): [1] * 5}, "abc")
    with pytest.raises(ValueError, match="missing rank"):
        predictors({**fields, "d": [np.nan] * 5}, "abc")


def test_maturity_and_equal_month_penalty():
    x, _ = predictors({"a": [-1] * 5, "b": [1] * 5}, "ab")
    obs = sample("2020-01-12", "2020-08-15", x, {"a": -9, "b": 7}, "ab")
    np.testing.assert_equal(obs.target, [[-1, -6], [1, 6]])
    history = [obs] * 23
    late_end = replace(obs, end="2020-08")
    late_release = replace(obs, ready="2020-09-12")
    assert not fit(history + [late_end, late_release], "2020-08", "2020-09-12")[0]
    models, trace = fit(
        history + [obs, late_end, late_release], "2020-08", "2020-09-12"
    )
    assert trace["months"] == 24
    for a, p in (("B", 2), ("R", 5)):
        # 24 monthly means, each x row is +/-0.5 in every column.
        np.testing.assert_allclose(
            models[a], np.tile([2 / (p + 1), 12 / (p + 1)], (p, 1))
        )
    with pytest.raises(ValueError, match="impossible"):
        sample("2020-01-12", "2020-07-14", x, {}, "ab")


def test_direction_needs_both_outputs_and_size_alone_never_flips():
    pred = {"B": [-1, 1], "R": [1, 4]}
    assert adjust(-2, pred) == {"B": -2, "R": 1, "A": -1, "F": 1}
    assert adjust(2, pred) == {"B": 2, "R": 2, "A": 3, "F": 3}
    assert adjust(0, pred) == dict.fromkeys("BRAF", 0)
    assert adjust(1, {}) == dict.fromkeys("BRAF", 1)
    assert adjust(-2, {"B": [0, 2], "R": [1, 0]})["F"] == -1


def test_rank_pairs_match_call_and_weight_months_equally():
    def row(y, value):
        return {
            "observed_sign": y,
            "forecast_sign": {"L": int(np.sign(value))},
            "forecast_pct": {"L": value},
            "estimate": {"B": [0], "R": [value]},
            "raw": [value, -value],
        }

    z = ordering(
        [
            {"cities": {"a": row(1, 2), "b": row(-1, 1), "c": row(-1, -1)}},
            {"cities": {"a": row(1, 1), "b": row(-1, 2), "c": row(-1, 2)}},
            {"cities": {"a": row(1, -1), "b": row(-1, 1)}},
        ]
    )
    assert (z["months"], z["pairs"]) == (2, 3)
    assert z["win_rate"] == dict.fromkeys("LBRTD", 0.5)
