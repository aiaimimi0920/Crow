from collections import Counter

import pytest

from scripts.analysis.run_city_revision_repartition import decide, partitions, trial


def test_full_group_exclusion_and_reproducibility() -> None:
    cities = [str(i) for i in range(36)]
    a = partitions(cities, 5)
    assert a == partitions(cities[::-1], 5) and a[0] != a[1]
    for g in a:
        assert sorted(Counter(g.values()).values()) == [8, 8, 20]
        for k, p in g.items():
            assert k not in p and {j for j in cities if g[j] != p} == p
    with pytest.raises(ValueError, match="distinct"):
        partitions(cities[:-1] + ["0"], 1)


def test_up_only_and_strict_isolation() -> None:
    peers = [(1, 1)] * 4
    down = {"forecast_pct": {"N": -1, "I": 2, "B": 2}, "flip": True}
    d = decide(down, peers)["forecast_pct"]
    assert d["W"] == 2 and d["B"] == d["M"] == d["H"] == -1
    up = {"forecast_pct": {"N": 1, "I": -2, "B": -2}, "flip": True}
    u = decide(up, [(-1, -1)] * 4)["forecast_pct"]
    assert u["B"] == -2 and u["H"] == 0.5
    with pytest.raises(ValueError, match="own city"):
        trial(
            {}, {}, [("wide", "a", "t", "d", up)], {"a": frozenset({"a"})}, 1, Counter()
        )
