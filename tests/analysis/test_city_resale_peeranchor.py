import numpy as np
import pytest

from scripts.analysis.city_resale_peeranchor import decide, evaluate, freeze, poll


def test_strict_majority_empty_or_tied_weak_side_and_flat_calls():
    votes = np.array([-1] * 12 + [1] * 4 + [-1] * 4)
    weights = np.array([0.5] * 12 + [0.25] * 8)
    p = poll(votes, weights)
    assert p["large"] == p["majority"] == -1
    assert p["agree"] == p["unanimous"] == 0
    votes[12] = 0
    assert poll(votes, weights)["agree"] == -1
    votes[:2] = 0
    assert poll(votes, weights)["large"] == 0
    assert poll(np.ones(20), np.ones(20))["agree"] == 0
    assert poll(np.array([1] * 10 + [0] * 10), weights)["majority"] == 0
    with pytest.raises(ValueError):
        poll(votes[:-1], weights)


def test_ties_and_disagreeing_latest_price_do_not_change_definitions():
    p = poll(np.ones(20), np.array([0.5] * 11 + [0.1] * 9))
    row = {"poll": p, "strength": [0.5, 0.0], "price": [1, -1]}
    assert decide(-2, row, 0) == {
        "N": -2,
        "B": -2,
        "H": 1,
        "G": -2,
        "W": -2,
        "P": -2,
        "M": -2,
    }
    assert decide(-2, row, 1) == {
        "N": -2,
        "B": 1,
        "H": 1,
        "G": 1,
        "W": 1,
        "P": -2,
        "M": 1,
    }
    assert set(decide(0, row, 1).values()) == {0}
    assert set(decide(2, None, 0).values()) == {2}


def test_unanimous_control_survives_projection_and_scoring():
    c = {"forecast_pct": {"U": -2, "N": -2}, "observed_sign": 1, "observed_pct": 1}
    days = [f"{year}-{month:02}-12" for year in (2023, 2024) for month in range(1, 13)]
    rows = [{"origin": t, "cities": {"北京": c}} for t in days]
    record = {"poll": poll(np.ones(20), np.ones(20)), "strength": [0.2], "price": [1]}
    g = evaluate(rows, {days[-1]: record}, ["北京"])
    assert g["all"]["pairs"]["G-N"]["net"] == 1
    assert g["all"]["pairs"]["B-N"]["net"] == 0


def test_other_test_city_and_future_cannot_change_peer_panel():
    calls = np.ones((14, 22))
    ticks = np.full((20, 22), 1001)
    windows = [{"origin": i, "issued_on": i + 2} for i in range(14)]
    args = calls, ticks, list(range(20)), windows, 2
    first = freeze(*args)
    assert list(first) == [12, 13]
    calls[:, 21] = -2
    calls[13, :] = -3
    ticks[15:] = 900
    assert freeze(*args)[12] == first[12]
    windows[12]["issued_on"] = 13
    with pytest.raises(ValueError):
        freeze(*args)
