"""Broad but fading participation is not the same as a negative majority."""

import pytest

from scripts.analysis.city_resale_laggard import apply, market


@pytest.mark.parametrize("s", [1, -1])
def test_flat_supporters_count_as_stalling(s):
    seqs = (
        [[1000, 1000, 1000 + s]] * 4 + [[1000, 1000 + s, 1000]] * 2 + [[1000] * 3] * 3
    )
    assert market(seqs) == (s, True, False)
    assert market(seqs + [[1000] * 3]) == (0, False, False)
    p, q, already = apply(s, [1000, 1000 + s, 1000], market(seqs))
    assert q == 0 and not already
    assert p["B"] == -s / 2 and p["C"] == p["L"] == s


def test_strict_opposition_and_prior_calls():
    signal = market([[1003, 1000, 999]] * 2 + [[1000, 1000, 1001]] * 4)
    assert signal == (1, True, True)
    p, q, prior = apply(-1, [999, 999, 999], signal)
    assert q == -1 and prior and p["B"] == -1
    assert apply(0, [999, 999, 999], signal)[0]["B"] == 0
    assert apply(1, [1000, 1000, 999], signal)[0]["L"] == -0.5
