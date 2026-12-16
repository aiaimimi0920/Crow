import pytest

from scripts.analysis.run_city_saving_leader import decide, leader, paths


def test_single_spike_is_not_robust() -> None:
    pool = {str(i): paths([999] * 3) for i in range(3)}
    assert leader("x", paths([998, 999, 1010]), pool) == (False, True)
    assert leader("x", paths([999, 1002, 1002]), pool) == (True, True)
    with pytest.raises(ValueError, match="quarter"):
        paths([1000] * 2)


def test_ties_and_denominator_exclude_self() -> None:
    own = paths([1002] * 3)
    down = paths([999] * 3)
    pool = {"x": own, "a": down, "b": down, "c": down, "d": own}
    assert leader("x", own, pool) == (True, True)
    assert leader("y", own, pool) == (False, False)
    assert leader("x", own, {"x": own, "a": down, "b": own}) == (False, False)


def test_deposits_distinguish_weak_credit_from_joint_slowing() -> None:
    f = dict.fromkeys("UQTDZB", -0.5)
    old = {**f, "X": -0.5, "N": -0.5}
    groups = [{"x": paths([1002] * 3), "a": paths([999] * 3)}] * 4
    for s in (-1, 0, 1):
        flow = {"saving": s, "loan": -1}
        row = decide(f, old, "x", groups, flow)
        assert row["forecast_pct"]["M"] == 0.25
        assert row["forecast_pct"]["B"] == (0.25 if s == -1 else -0.5)
        assert not decide(f, old, "x", [], flow)["local"]
