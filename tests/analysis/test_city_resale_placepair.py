"""Selection precedes label access; a single province cannot vote for itself."""

import pytest

from scripts.analysis.city_resale_placepair import choose, compare, contrast


def test_touching_bands_are_not_decisive():
    assert compare((3, 4), (1, 3)) == 0
    assert compare((3, 4), (1, 2)) == 1
    assert compare((1, 2), (3, 4)) == -1


@pytest.mark.parametrize("h,k,r", [(1, "b", "a"), (-1, "a", "b")])
def test_outside_and_alternative(h, k, r):
    paths = {"a": [1003] * 6, "b": [997] * 6}
    calls = {k: 2 * h, r: h}
    regions = {"x": ["a", "b"]}
    rows, logs = choose(paths, calls, regions, {"a"})
    assert not logs and rows[k]["actions"] == "C"
    paths.update(c=paths["a"], d=paths["b"])
    calls.update(c=1, d=-1)
    regions["y"] = ["c", "d"]
    rows, logs = choose(paths, calls, regions, {"a", "c"})
    assert logs == [[k, r, 1]]
    assert rows[k]["actions"] == "PBC" and rows[r]["actions"] == "D"
    assert contrast([], set())["vs_small"] is None


def test_second_province_opposes_even_if_more_pairs_locally():
    paths = {k: [1004 if k in "ade" else 996] * 6 for k in "abcdef"}
    regions = {"r": ["a", "b", "c"], "s": ["d", "e", "f"]}
    rows, logs = choose(paths, dict.fromkeys(paths, 1), regions, {"a", "f"})
    assert not logs
    assert {k: v["actions"] for k, v in rows.items()} == dict.fromkeys("bcf", "C")
