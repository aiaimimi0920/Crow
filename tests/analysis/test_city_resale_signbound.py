from itertools import product
from math import prod

import pytest

from scripts.analysis.city_resale_signbound import (
    choose,
    endpoint_path,
    interval,
    label,
)


def test_noise_bound_is_directional_and_does_not_consult_outcome():
    assert choose(0.30, -0.5) == -0.5
    assert choose(-0.30, 0.5) == -0.30
    assert choose(0.31, -1) == 0.31
    with pytest.raises(ValueError, match="opposite"):
        choose(-1, -0.5)


def fixture(ticks, signs):
    rows = []
    for i, s in enumerate(signs):
        x = ticks[i : i + 6]
        rows.append(
            {
                "city": "x",
                "origin": f"2024-0{i + 1}-12",
                "L": s,
                "N": -s,
                "ticks": x,
                "signs": [label(x, 0), 1 if prod(x) > 10**18 else -1, label(x, 63)],
            }
        )
    return rows


def test_endpoint_program_matches_every_shared_path_and_witness():
    ticks = [1000, 1001, 999, 1000, 999, 1001, 1000, 1000, 1000]
    signs = [-1, 1, -1, 1]
    rows = fixture(ticks, signs)

    def score(bits):
        x = [2 * v + 2 * int(b) - 1 for v, b in zip(ticks, bits, strict=True)]
        return sum(
            s * (1 if prod(x[i : i + 6]) > 2000**6 else -1) for i, s in enumerate(signs)
        )

    values = [score(bits) for bits in product("01", repeat=len(ticks))]
    for sense, best in ((1, max(values)), (-1, min(values))):
        value, witness = endpoint_path(rows, "L", sense)
        assert value == best == score(witness)


def test_conflicting_edges_are_not_reported_as_jointly_attained():
    rows = fixture([1002, 1000, 1000, 1000, 1000, 1000, 998], [1, -1])
    z = interval(rows, "L", {r["origin"]: i for i, r in enumerate(rows)})
    assert z["outer"] == [-2, 2]
    assert z["endpoint"] == [0, 2] and not z["exact"]
    assert z["also_without_bj"] == [-2, 0]
    with pytest.raises(ValueError, match="duplicate"):
        endpoint_path(rows + [rows[0]], "L", 1)
