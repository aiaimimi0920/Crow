import pytest

from scripts.analysis.run_city_peer_transfer import decide, transition


def test_exclude_self_while_preserving_flat_denominator():
    old = {"a": 1, "b": 1, "c": 0, "d": 1}
    now = {"a": -1, "b": -1, "c": 0, "d": 1}
    rows = [old] * 5 + [now]
    assert not transition(rows, set(old), 1)
    assert transition(rows, {"a", "b", "c"}, 1)
    assert not transition(rows[1:], {"a", "b", "c"}, 1)
    c = {
        "forecast_pct": {"U": 1, "Z": 2, "D": 2, "B": -1},
        "observed_sign": 1,
        "observed_pct": 2,
    }
    assert decide(c, "d", rows, {"P": set(old)}, 0)["forecast_sign"]["P"] == -1
    with pytest.raises(ValueError, match="reconstruct"):
        decide(c, "d", rows, {"P": set(old)}, 1)


def test_same_current_side_is_required_in_every_old_vote():
    old = {"a": -1, "b": -1, "c": 0}
    new = {"a": 1, "b": 1, "c": 0}
    assert transition([old] * 3 + [new] * 3, set(old), -1)
    assert not transition([old, new, old] + [new] * 3, set(old), -1)
