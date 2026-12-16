from datetime import date

import pytest

from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.city_diffusion import decide, diffusion, project, score
from scripts.analysis.city_diffusion_metrics import higher, intervals, risk
from src.analysis.six_month.contracts import add_months


def panel():
    cal = {
        date(2025, m, 1): (date(2025, m + 1, 16), {"北京": v})
        for m, v in enumerate((99.0, 100.0, 100.5, 80.0), 1)
    }
    return cal, {b: cal.copy() for b in BANDS}


def window():
    return {
        "origin": "2025-05-12",
        "issued_on": "2025-05-12",
        "last_observation": "2025-03",
        "target_month": "2025-11",
    }


def values(u=2, b=1):
    return {
        "initial": u,
        "union": u,
        "pivot": u,
        "vote": u,
        "recency": b,
        "rescaled": b,
    }


def test_uses_all_nine_votes_not_magnitudes_or_later_reports():
    data = panel()
    groups = {"test": ("北京",)}
    w = window()
    before = project(data, groups, "initial", w)
    assert before["cities"]["北京"]["net"] == 9
    assert "observed_pct" not in before["cities"]["北京"]
    for b in BANDS:
        data[1][b][date(2025, 4, 1)] = (date(2025, 5, 16), {"北京": 120.0})
    assert project(data, groups, "initial", w) == before
    w.update(issued_on="2025-05-16", last_observation="2025-04")
    assert project(data, groups, "revision", w)["cities"]["北京"]["net"] == 18
    w.update(issued_on="2025-05-17")
    with pytest.raises(ValueError, match="first price"):
        project(data, groups, "revision", w)


def test_one_late_band_forces_abstention_only_for_the_warning():
    data = panel()
    data[1][BANDS[1]][date(2025, 2, 1)] = (date(2025, 5, 13), {"北京": 102.0})
    assert diffusion(data[1], date(2025, 3, 1), date(2025, 5, 12), "北京") is None
    w = window()
    call = project(data, {"test": ("北京",)}, "initial", w)
    cell = call["cities"]["北京"]
    f = cell["forecast_pct"]
    assert cell["warning"] is None and f["candidate"] == f["union"] != 0
    prior = {
        **w,
        "cities": {"北京": {**cell, "observed_pct": 2, "observed_sign": 1}},
        "label_ready": "2025-12-15",
    }
    assert score(call, prior)["cities"]["北京"]["observed_pct"] == 2
    assert "observed_pct" not in cell
    prior["cities"]["北京"]["forecast_pct"] = values()
    with pytest.raises(ValueError, match="control"):
        score(call, prior)


@pytest.mark.parametrize(
    ("net", "alert", "flip"),
    [
        (None, None, False),
        (-1, True, True),
        (0, True, False),
        (7, True, False),
        (8, False, False),
    ],
)
def test_independent_direction_and_magnitude_edits(net, alert, flip):
    for sign in (-1, 1):
        c = decide(values(2 * sign, sign), None if net is None else net * sign)
        assert c["warning"] is alert
        assert c["forecast_pct"]["candidate"] == (-1 if flip else 2) * sign
        assert c["forecast_pct"]["shrunk"] == (0.5 if alert else 1) * sign
    assert decide(values(0, 0), net)["warning"] is None
    with pytest.raises(ValueError, match="sizing"):
        decide(values(2, -1), net)


def test_missing_group_not_counted_as_quiet_or_a_zero_gap():
    def example(net, truth):
        return {**decide(values(), net), "observed_sign": truth, "observed_pct": truth}

    a, b, missing = example(7, -1), example(8, 1), example(None, 1)
    g = risk([a, b, missing])
    assert (g["flagged"], g["quiet"], g["unavailable"]) == (1, 1, 1)
    assert g["gap_pp"] == 100 and g["error_capture"] == 1
    assert not higher(risk([missing, b]))
    rows = [
        {
            "origin": str(add_months(date(2020, 1, 12), i)),
            "cities": {"a": a, "b": missing},
        }
        for i in range(24)
    ]
    result = intervals(rows)
    assert result[12]["empty"] == 4000 and result[24]["gap_pp"] is None
    for w in rows:
        w["cities"]["b"] = b
    assert intervals(rows)[12]["gap_pp"] == [100, 100]
