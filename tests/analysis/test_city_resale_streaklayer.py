import pytest

from scripts.analysis.city_resale_streaklayer import deletion, vote


def test_parallel_baseline_is_not_an_internal_step():
    a = dict.fromkeys("NUXZBLJA", 1)
    b = dict.fromkeys("NUXZBLJA", -1)
    a["J"], b["J"] = -1, 1
    assert vote(a, b, False)["actions"] == "D"
    a["X"], b["Z"] = -1, 1
    assert vote(a, b, False)["actions"] == "CD"
    b["X"] = 1
    assert vote(a, b, False) == {
        "actions": "PCD",
        "crossed": "XJ",
        "opposition": ["XJ", "XZJ"],
    }
    assert vote(a, a, False)["actions"] == ""
    assert vote(a, a, True)["actions"] == "PBCD"
    b["A"] = 0
    assert vote(a, b, False)["actions"] == ""


def test_wrapped_block_keeps_months_without_actions():
    months = list("abcd")
    rows = [
        {"origin": t, "net": v, "adverse": v, "delta": -v}
        for t, v in zip("abd", [1, -1, 1], strict=True)
    ]
    assert deletion(months, 2, rows, 2) == {
        "blocks": 4,
        "min_net": -1,
        "max_mae_change": 0.25,
        "positive": 2,
    }
    with pytest.raises(ValueError, match="block"):
        deletion(months, 4, rows, 2)
