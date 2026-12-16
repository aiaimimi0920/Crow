import pytest

from scripts.analysis.city_resale_drainpeer import apply, compare, decision


def test_half_cell_overlap_in_both_columns():
    rows = {"a": [-4, -3], "b": [1, -2], "c": [1, -2], "d": [1, -1], "e": [0, -1]}
    assert compare(rows, "a", rows["a"])["isolated"]
    rows["a"] = [-4, -2]
    assert not compare(rows, "a", rows["a"])["behind"]
    with pytest.raises(ValueError, match="edition"):
        compare(rows, "a", [-3, -2])


def test_exclude_self_require_four_peers_and_positive_lower_bound():
    rows = {"a": [-5, -3], "b": [0, -1], "c": [0, -1], "d": [1, -1], "e": [1, -1]}
    z = compare(rows, "a", rows["a"])
    assert z["center"] == [0.5, -1] and z["behind"] and not z["isolated"]
    del rows["e"]
    assert not compare(rows, "a", rows["a"])["behind"]


def test_selected_edition_not_previous_or_weaker_source():
    w = {"gj": {"codes": ["old", "new"], "cities": {"a": {"used": [-70, -12]}}}}
    lookup = {"new": {"a": [-70, -12], **{k: [6, 1] for k in "bcde"}}}
    shock = {"source": "gj", "alarm": True, "severe": True}
    info = decision(w, "a", shock, lookup)
    assert info["actions"] == "PBD"
    assert decision(w, "a", dict(shock, alarm=False), lookup) is None
    c = {
        "observed_pct": -0.7,
        "observed_sign": -1,
        "rank": None,
        "forecast_pct": dict.fromkeys("NLJA", 2.0),
        "forecast_sign": {"A": 1},
    }
    r = apply(c, info)
    assert [r["forecast_pct"][a] for a in "PABCD"] == [-1, 2, -1, 1, -1]
