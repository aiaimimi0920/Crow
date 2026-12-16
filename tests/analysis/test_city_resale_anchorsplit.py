import numpy as np
import pytest

from scripts.analysis.city_resale_anchorsplit import decide, estimate, predict
from scripts.analysis.run_city_resale_anchorsplit import attribution, first


def test_separated_fit_matches_explicit_augmented_regression():
    rng = np.random.default_rng(42)
    x = rng.normal(size=(38, 20, 4))
    y = rng.choice([-1, 1], (38, 20))
    now = rng.normal(size=(23, 4))
    result = estimate(x, y, now)
    b = x.mean(axis=1)
    mat = np.vstack(
        [np.r_[v - mean, mean] for block, mean in zip(x, b, strict=True) for v in block]
    )
    beta = np.linalg.lstsq(
        np.vstack([mat, np.sqrt(120) * np.eye(8)]),
        np.r_[y.ravel(), np.zeros(8)],
        rcond=None,
    )[0]
    np.testing.assert_allclose(
        beta, np.r_[result["local_beta"], result["market_beta"]], atol=1e-12
    )
    shifted = now.copy()
    shifted[-1] += 25
    other = estimate(x, y, shifted)
    for k, v in result["scores"].items():
        np.testing.assert_allclose(v[:2], other["scores"][k][:2])
    with pytest.raises(ValueError):
        estimate(x, y[:, :19], now)


def test_no_local_fit_when_all_labels_agree_by_month():
    x = np.random.default_rng(1).normal(size=(40, 20, 4))
    scores = estimate(x, np.ones((40, 20)), np.ones((22, 4)))["scores"]
    assert scores["V"] == [0, 0]
    assert scores["S"] == scores["M"]


def test_strict_opposition_and_attribution():
    row = {
        "scores": {
            "S": [-1, -3],
            "D": [0, -1],
            "M": [-2, -2],
            "V": [1, -1],
            "E": [0, 0],
            "R": [0, 0],
        }
    }
    assert decide(2, row, 0)["J"] == 2
    assert decide(2, row, 1)["J"] == -1
    assert set(decide(0, row, 1).values()) == {0}
    assert set(decide(2, None, 0).values()) == {2}
    base = {"city": "甲", "month": "2019-10"}
    events = [
        dict(base, issued="2019-12-12", flips="SM", gain=-1),
        dict(base, issued="2019-11-18", flips="SDMVJ", gain=1),
    ]
    a = attribution(events)
    assert a["S_only"] == a["market"] == {"n": 1, "net": -1}
    assert a["shared"] == a["both"] == first(events)["S"] == {"n": 1, "net": 1}


def test_first_fit_excludes_label_ending_in_latest_release():
    ticks = np.full((60, 22), 1000)
    days = list(range(60))
    signs = np.zeros((45, 22))
    windows = [{"origin": i, "issued_on": i + 2} for i in range(45)]
    ref = {44: {"n": 36, "scores": {"D": [0, 0]}}}
    clean = predict(ticks, days, windows, signs, 2, ref)
    ticks[46:, :20] = 1010
    assert predict(ticks, days, windows, signs, 2, ref) == clean
    windows[44]["issued_on"] = 45
    with pytest.raises(ValueError, match="publication"):
        predict(ticks, days, windows, signs, 2, ref)
