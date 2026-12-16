"""Common and residual opposition must each survive uncertainty in both points."""

import pytest

from scripts.analysis.city_resale_fanmarket import components, counts, flags


def test_components():
    common = components([-5] * 6, [[-5] * 6] * 8, 1, 1)
    relative = components([-5] * 6, [[2] * 6] * 9, 1, 1)
    joint = components([-12] * 6, [[-5] * 6] * 9, 1, 1)
    assert flags([common, common]) == "B"
    assert flags([relative, relative]) == "C"
    assert flags([common, relative]) == "D"
    assert flags([joint, joint]) == "PBC"
    with pytest.raises(ValueError, match="insufficient"):
        components([0] * 6, [[1] * 6] * 7, 1, 1)


def test_residual_rounding():
    assert counts([0] * 6, 1, 1) == [0, 0]
    assert components([-6] * 6, [[-5] * 6] * 8, 1, 1)[1] == [0, 0]
