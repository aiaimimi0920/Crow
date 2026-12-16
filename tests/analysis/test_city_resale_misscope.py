from collections import Counter

import pytest

from scripts.analysis.city_direction import direction
from scripts.analysis.city_resale_misscope import (
    attribution,
    changed,
    display,
    large_moves,
    majority,
    peer_book,
    shown,
)


def cell(n, j, y):
    f = {"N": n, "J": j, "L": n}
    return {
        "forecast_pct": f,
        "forecast_sign": {key: direction(v) for key, v in f.items()},
        "observed_pct": y,
        "observed_sign": direction(y),
    }


def row(t, *cs):
    return {"origin": t, "issued_on": t, "cities": dict(enumerate(cs))}


def test_display_keeps_denominator_and_does_not_count_a_flat_as_directional():
    cs = [cell(0.003, -0.003, -1), cell(-1, 1, -1), cell(0, 0, 0)]
    assert shown(-0.005) == -1 and shown(0.005) == 1
    z = display(cs, "J")
    assert z["raw"]["hits"] == 2 and z["zero"] == 2
    assert z["directional_n"] == 1 and z["directional_hits"] == 0
    changes = changed(cs, "N")
    assert changes["visible"]["net"] == -1 and changes["zero_side"]["net"] == 1


def test_exclude_self_keep_abstentions_in_majority_denominator():
    assert majority(Counter([1, 1, 0, 0]), 1) == 0
    assert majority(Counter([1, 1, 0, 0]), 0) == 1
    assert majority(Counter([-1, -1, 1, 1]), 1) == -1
    assert attribution(-1, -1, 1) == "against_market"
    assert attribution(0, -1, 1) == "mixed"
    assert attribution(1, 0, 1) == "aligned_other"


def test_full_market_instead_of_subset_and_no_early_substitution():
    c = cell(1, -1, 1)
    market = row("b", c, c, c, cell(1, 0, -0.999))
    book = peer_book([market])
    z = large_moves([row("a", c), row("b", c)], book)
    assert z["category"]["unavailable"]["missed"] == 1
    assert z["category"]["collective"]["missed"] == 1
    assert large_moves([market], book)["origin"]["b"]["n"] == 3
    with pytest.raises(ValueError, match="missing"):
        large_moves([row("c", c)], book)
    with pytest.raises(ValueError, match="misaligned"):
        large_moves([row("b", cell(1, 1, 1))], book)
    with pytest.raises(ValueError, match="duplicate"):
        peer_book([market, market])
