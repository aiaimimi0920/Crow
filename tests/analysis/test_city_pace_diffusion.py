from datetime import date

import pytest

from scripts.analysis.run_city_pace_diffusion import decide, diffusion


def test_disjoint_panels_must_be_complete_and_public():
    m = date(2020, 1, 1)
    prices = {
        name: {m: (date(2020, 2, 15), {name + str(i): 100.0 for i in range(n)})}
        for name, n in zip(
            ("primary", "external", "replication", "fresh", "wide"),
            (4, 12, 8, 8, 20),
            strict=True,
        )
    }
    assert not diffusion(prices, m, "2020-02-14")
    assert len(diffusion(prices, m, "2020-02-15")) == 52
    del prices["wide"][m][1]["wide0"]
    with pytest.raises(ValueError):
        diffusion(prices, m, "2020-02-15")


def test_only_opposite_panels_vote_and_tie_is_not_confirmation():
    f = dict.fromkeys("UQTDZB", 2)
    old = {**f, "X": 2, "N": 2, "M": -1}

    def call(a, b):
        r = decide(
            "own",
            f,
            old,
            "brake",
            {
                "own": ("a", 16, 16, 16),
                "other": ("b", a, 8, 16),
                "last": ("c", b, 10, 20),
            },
        )
        assert not r["strict"]
        return [r["forecast_pct"][j] for j in "BMN"]

    assert call(8, 10) == [2] * 3
    assert call(9, 10) == [2, -1, 2]
    assert call(9, 11) == [-1, -1, 2]
    assert decide("own", f, old, "brake", {})["forecast_pct"]["M"] == 2
    with pytest.raises(ValueError):
        decide("own", f, old, None, {})
