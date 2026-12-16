import pytest

from scripts.analysis.city_resale_dipcap import decide, interval


def test_direction_overrides_cap_without_double_shrinking():
    assert decide(-2, True, -0.1) == dict.fromkeys("FPHT", 1)
    assert decide(-2, False, -0.1) == {"F": -2, "P": -0.1, "H": -1, "T": -1}
    assert decide(1, False, 1) == {"F": 1, "P": 1, "H": 0.5, "T": 1}
    assert decide(1, False, None) == dict.fromkeys("FPHT", 1)
    with pytest.raises(ValueError):
        decide(1, False, -1)
    with pytest.raises(ValueError):
        decide(-2, True, None)


def test_interval_preserves_constant_with_partial_block():
    assert interval([0.25] * 70) == [0.25, 0.25]
