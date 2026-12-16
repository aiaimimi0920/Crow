import numpy as np
import pytest

from scripts.analysis.city_fold_harness import project
from scripts.analysis.city_resale_halfanchor import (
    actions,
    audit,
    cell,
    choose,
    contrasts,
)
from tests.analysis.test_city_resale_halfpath import IDS, sample


def test_target_fit_applies_to_peers_even_if_other_groups_have_opposite_intercept():
    rows, cal = sample()
    w = rows[0]
    fits = {}
    for group in ("all", "fresh", "replication", "wide"):
        beta = np.zeros((10, 4))
        beta[0] = -3 if group == "fresh" else 3
        fits[group] = {"beta": beta.tolist()}
    stage = {**w, "fits": fits}
    out = actions(w, cal, IDS, stage)
    assert out == {"A": "", "B": "", "C": "R", "D": "", "E": ""}
    with pytest.raises(ValueError, match="unmatched anchor panel"):
        actions(w, cal, IDS, {**stage, "reference_month": "2015-12"})


def test_contrasts_leave_target_out_and_center_each_score():
    x = np.array([[1, 1], [1, 0], [1, -1]])
    beta = np.array([[30, 40], [1, 2]])
    scores, d, anchor = contrasts(x, np.array([-1, 1, 0]), beta)
    assert scores[0].tolist() == [31, 42]
    assert d.tolist() == [[1.5, 3], [0, 0], [-1.5, -3]]
    assert anchor.tolist() == [0.5, -0.5, 0]
    with pytest.raises(ValueError, match="no anchor peers"):
        contrasts(x[:1], np.array([1]), beta)


def test_same_common_shift_is_filtered_and_placebo_is_local():
    same = np.ones(4)
    assert choose(-1, same, 0 * same, 0 * same, -1) == "R"
    assert choose(-1, same, same, 0 * same, -0.5) == "SARLH"
    assert choose(-1, same, 0 * same, same, -0.5) == "RP"
    assert choose(-1, same, 0 * same, same, 0.5) == "SARMPLH"
    assert choose(0, same, 0 * same, same, -0.5) == ""


def test_estimate_separation_and_exact_zero():
    assert choose(-1, np.array([1, -1, 1, -1]), np.ones(4), np.zeros(4), 0) == "SAR"
    assert choose(1, np.array([-1, 1, -1, 1]), -np.ones(4), np.zeros(4), 1) == "R"
    assert choose(1, np.array([0, -1, -1, 1]), -np.ones(4), np.zeros(4), 0) == "AL"
    c = cell({"forecast_pct": {"K": -3, "U": -4}}, "SAR")
    assert c["forecast_pct"]["D"] == -1.5 and c["forecast_pct"]["R"] == 1.5


def test_random_net_preserves_month_and_original_side():
    rows, cal = sample()
    w = rows[0]
    for r in cal.values():
        r["ticks"]["B"] = [999]

    def make(x, y, picks):
        return cell(
            project(
                {"forecast_pct": {"U": x}, "observed_sign": y, "observed_pct": y},
                {"K": x},
            ),
            picks,
        )

    w["cities"] = {
        "A": make(-1, 1, "SAR"),
        "B": make(-1, -1, "R"),
        "C": make(1, 1, "SAR"),
    }
    result = audit([w], cal)
    assert result["random_net"] == -1
    assert result["S-K"]["net"] == 0 and result["groups"]["kept"]["both"] == 1
