import numpy as np

from scripts.analysis.city_resale_anchordirect import (
    decide,
    estimates,
    features,
    unique,
)


def test_each_split_rebuilds_market_from_its_own_cities():
    ticks = np.array([[1010, 900, 1000, 995]] * 3)
    x = features(ticks, [1, -1, 1, -1], np.array([0, 2]))
    assert x[-1].tolist() == [-0.5, -0.5, -0.5, 0.5, 0.5, 0.5, -1]


def test_contiguous_deletion_matches_individual_refits():
    rng = np.random.default_rng(16)
    x = rng.normal(size=(51, 4, 7))
    y = rng.choice([-1, 1], (51, 4))
    test = rng.normal(size=(3, 7))
    history = [(a.T @ a / 4, a.T @ b / 4) for a, b in zip(x, y, strict=True)]
    assert estimates(history[:47], test, True)[1] is None
    _, bounds = estimates(history, test, True)
    candidates = np.array(
        [estimates(history[:i] + history[i + 12 :], test, False)[0] for i in range(40)]
    )
    np.testing.assert_allclose(
        bounds,
        np.column_stack([candidates.min(axis=0), candidates.max(axis=0)]),
        atol=1e-12,
    )


def test_halves_and_leave_year_must_confirm_separately():
    scores = {"D": [1], "L": [1], "R": [-1], "bounds": [[0.1, 1]]}
    row = {"scores": scores}
    assert decide(-2, row, 0) == {
        "N": -2,
        "D": 1,
        "L": 1,
        "R": -2,
        "M": 1,
        "B": -2,
        "T": 1,
        "H": -2,
    }
    scores.update(R=[1], bounds=[[0, 1]])
    f = decide(-2, row, 0)
    assert f["B"] == 1 and f["H"] == -2 and f["T"] == -2
    assert set(decide(0, row, 0).values()) == {0}


def test_first_action_is_not_selected_by_outcome_or_stage():
    a = {
        "issued": "2021-08-12",
        "month": "2021-06",
        "city": "北京",
        "flips": ["B", "D"],
        "gain": 1,
    }
    b = {**a, "issued": "2021-07-15", "flips": ["D"], "gain": -1}
    g = unique([a, b])
    assert g["B"] == {"n": 1, "net": 1}
    assert g["D"] == {"n": 1, "net": -1}
