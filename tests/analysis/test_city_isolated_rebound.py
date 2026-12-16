from scripts.analysis.run_city_isolated_rebound import PANELS, decide, isolated, votes


def test_strict_minority_excludes_self_and_counts_flat():
    g = {"a": 1, "b": 1, "c": -1, "d": 0}
    assert isolated(g, "a")
    assert not isolated(g, "c")
    assert not isolated(g, "other") and not isolated({}, "a")


def test_only_available_votes():
    w = {
        "origin": "2024-01-12",
        "reference_month": "2023-11",
        "issued_on": "2024-01-12",
    }
    data = {
        name: {**w, "cities": {name: {"forecast_sign": {"X": 1}}}}
        for group in PANELS.values()
        for name in group
    }
    assert votes(data, w)["main"] == {"primary": 1, "external": 1}
    data["external"]["issued_on"] = "2024-01-13"
    data["fresh"]["reference_month"] = "2023-12"
    assert set(votes(data, w)) == {"replication", "wide"}


def test_bear_protection_and_ablation():
    f = dict.fromkeys("UQTDZB", 2)

    def call(group, v):
        p = decide(f, "a", group, v)["forecast_pct"]
        return [p[k] for k in "BMNX"]

    down = {"main": {"b": -1}}
    assert call(down, 10**36 - 1) == [-1, -1, -1, 2]
    assert call(down, 10**36) == [2, -1, 2, 2]
    assert call({"main": {"b": 1}}, 10**36 - 1) == [2, 2, -1, 2]
    assert call({}, None) == call({}, 10**36 - 1) == [2] * 4
    f["Z"] = 1
    assert call(down, 10**36 - 1) == [2] * 4
