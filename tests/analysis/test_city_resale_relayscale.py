from scripts.analysis.city_resale_relayfit import COLS
from scripts.analysis.city_resale_relayscale import scale, unique


def test_rescale_never_overrides_an_existing_bridge_change():
    gains = {k: (0.1, 0.2, 0.3) for k in COLS}
    f = scale(-2, 1, -1, gains)
    assert f["S"] == f["P"] == -3 and f["R"] == -2 and f["J"] == f["X"] == 1
    assert scale(-2, -2, -1, gains)["J"] == -3
    assert scale(-2, -1, -1, gains)["J"] == -1


def test_gain_and_coverage():
    gains = {k: (1, 1, 1e-11) for k in COLS}
    assert scale(2, 2, 1, gains)["S"] == 2
    assert set(scale(0, 0, None, None).values()) == {0}


def test_unique_per_city_and_price_month():
    assert unique(
        [
            ["b", "2020-05", "a", "2", 4],
            ["a", "2020-05", "a", "1", -2],
            ["a", "2020-05", "b", "1", 1],
        ]
    ) == {"n": 2, "gain": -1}
