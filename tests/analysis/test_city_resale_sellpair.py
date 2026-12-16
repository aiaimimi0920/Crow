"""Missing evidence and opposite reports are not independent endorsements."""

import pytest

from scripts.analysis.city_resale_sellpair import agree, replay


@pytest.mark.parametrize(
    "sides,expected",
    [
        ([0, 1, 0], 0),
        ([0, -1, -1], -1),
        ([1, 1, -1], 0),
        ([1, 0, 1], 1),
        ([0, 0, 0], 0),
    ],
)
def test_agreement(sides, expected):
    assert agree(sides) == expected


def test_cutoff():
    w = {"origin": "2018-01-12", "issued_on": "2018-01-11"}
    with pytest.raises(ValueError, match="early issue"):
        replay({"windows": [w]}, {})
