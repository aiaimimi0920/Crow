import pytest

from scripts.analysis.run_city_calendar_phase import decide, placebo, smooth
from scripts.analysis.run_city_local_calendar import SCALE


def test_alignment_is_circular_not_padded() -> None:
    flags = [True, True] + [False] * 9 + [True]
    assert smooth(flags) == [True] + [False] * 11
    with pytest.raises(ValueError, match="twelve"):
        smooth(flags[:-1])


def test_adjacent_phases_only_gate_one_clock() -> None:
    f = dict.fromkeys("UQTDZB", -0.5)
    old = {**f, "X": -0.5, "N": -0.5, "B": 0.25}
    history = [[(0, 0)] * 5 for _ in range(12)]
    ticks = [1010] + [1000] * 11
    history[5] = history[6] = [(SCALE, SCALE)] * 5
    row = decide(f, old, history, ticks)
    assert row["offsets"] == [-1, 0] and row["forecast_pct"]["B"] == -0.5
    assert row["forecast_pct"]["M"] == 0.25
    history[7] = history[6]
    assert decide(f, old, history, ticks)["forecast_pct"]["B"] == 0.25
    assert not decide(f, old, [], [])["ready"]
    with pytest.raises(ValueError, match="unshifted"):
        decide(f, old, history, [1000] * 12)


def test_same_offsets_in_both_stages() -> None:
    row = [0] * 12
    row[6] = 1
    joint = {
        s: {"focus": {"phase_by_city": {"B": {"x": [sign * i for i in row]}}}}
        for s, sign in [("initial", 1), ("revision", -1)]
    }
    result = placebo(joint, "B")
    assert result["expected"]["initial"] == 1 / 12
    assert result["means"]["initial"] == -result["means"]["revision"]
    assert result["joint_ge"] == round(4000 * result["means"]["initial"])
