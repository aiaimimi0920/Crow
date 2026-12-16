import pytest

from scripts.analysis.city_resale_breadthscale import apply, votes


@pytest.mark.parametrize("s", [-1, 1])
def test_less_supported_horizon_caps_only_expansion(s):
    p, tag = apply(s, 3 * s, (s / 2, s / 4))
    assert tag == "11" and p["B"] == 1.5 * s and p["H"] == 3 * s
    assert p["R"] == s and p["P"] == 2 * s
    p, t = apply(3 * s, s, (-s, -s))
    assert t is None and p["B"] == s and p["A"] == 3 * s


def test_divergence_does_not_reverse():
    p, tag = apply(-1, -3, (-1, 0))
    assert tag == "10" and p["B"] == p["H"] == -1
    assert apply(0, 0, (1, 1))[0]["B"] == 0
    with pytest.raises(ValueError, match="direction"):
        apply(1, -1, (1, 1))


def test_external_pool_cannot_include_own_city():
    from datetime import date

    with pytest.raises(ValueError, match="external"):
        votes(
            {date(2020, 1, 1): {"ticks": dict.fromkeys(range(16))}},
            {"reference_month": "2020-01"},
            dict.fromkeys(range(52)),
        )
