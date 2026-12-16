import pytest

from scripts.analysis.run_city_saving_confirm import decide, divergence
from scripts.analysis.run_city_saving_leader import paths


def test_center_is_exact_and_excludes_all_ties() -> None:
    x = 10**36
    both = {"a": (x, -1), "b": (x + 1, 1)}
    assert divergence(both)
    assert divergence({**both, "c": (x + 1, -1), "d": (x + 1, -1), "e": (x + 2, 1)})
    assert not divergence({"a": (x, -1), "b": (x, 1)})
    assert not divergence({**both, "c": (x, 0), "d": (x + 1, 1)})


def test_alarm_needs_both_peer_sets() -> None:
    f = dict.fromkeys("UQTDZB", -1.0)
    old = {**f, "X": -1.0, "N": -1.0, "M": -1.0}
    q = {"a": paths([1003] * 3), "b": paths([999] * 3)}
    flow = {"saving": -1, "loan": -1}
    up = {**old, "B": 0.5}
    row = decide(f, old, up, "a", q, {}, ({}, {}), flow)
    assert row["left"] and not row["right"] and row["forecast_pct"]["B"] == -1.0
    ext = {"c": paths([997] * 3)}
    assert decide(f, old, up, "a", q, {}, (ext, {}), flow)["forecast_pct"]["B"] == 0.5
    with pytest.raises(ValueError, match="union"):
        decide(f, old, old, "a", q, {}, (ext, {}), flow)


def test_downgrade_can_be_exclusive_to_reference_group() -> None:
    f = dict.fromkeys("UQTDZB", 1.0)
    old = {**f, "X": 1.0, "N": 1.0, "M": 1.0}
    group = {str(i): (i, i, 1, 1, True) for i in range(52)}
    ext = {"a": (1, -1), "b": (2, 1)}
    row = decide(f, old, old, "0", {}, group, ({}, ext), {"saving": -1, "loan": -1})
    assert row["forecast_pct"]["M"] == -0.5 and row["forecast_pct"]["B"] == 1.0
