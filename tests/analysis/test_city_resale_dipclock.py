import pytest

from scripts.analysis.city_resale_dipclock import arrivals, decide


def test_missing_flat_and_opposition_are_not_confirmation():
    assert decide(None, {}) == "B"
    assert (
        decide({"new": [1, 0], "old": [1, 1]}, {"a": ["d", True], "b": ["d", False]})
        == "BC"
    )
    assert decide({"new": [1, 1], "old": [-1, 1]}, {"a": ["d", True]}) == "PBD"


def test_publication_boundaries():
    t = "2021-02-12"
    r = {"complete": True, "ready": "2021-01-18", "cities": {"a": {"mom": 2}}}
    data = (
        {t: {"a": {"monthly": True, "registration": False}}},
        {},
        {"2020-12": r},
        {},
        {},
    )

    def fresh():
        return arrivals("2021-01-18", t, "a", data)["fresh"]

    assert not fresh()
    r["ready"] = "2021-01-19"
    assert fresh() == {"monthly": ["2021-01-19", True]}
    r["ready"] = t
    with pytest.raises(ValueError, match="late"):
        fresh()
