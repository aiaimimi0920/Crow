import pytest

from scripts.analysis.city_resale_fernpanel import paired, pool


def vote(p):
    return {"p": [[p, p, p]] * 2, "aux": {"raw": p, "common": p, "city": p}}


def test_complete_external_folds_only_and_strict_decimal_threshold():
    assert pool([vote(0.2), vote(0.8)])[2] == ""
    assert pool([vote(0.2), vote(0.8), vote(0.500000000001)])[2] == "PBCD"
    assert pool([vote(0.7), {"p": None}]) == (None, None, "")
    with pytest.raises(ValueError, match="wrong external"):
        pool([vote(0.6)])


def test_per_panel_action_average_is_not_action_on_average():
    rows = [
        {
            "origin": "2021-07-12",
            "net": 1,
            "adverse": -1,
            "delta": 0.2,
            "truth": [1, 0],
            "p": vote(0.45)["p"],
            "folds": {"0": vote(0.1), "1": vote(0.8), "simple": vote(0.9)},
        }
    ]
    report = paired(rows)
    assert report["single"]["per_panel"] == [0.5, 0.5, -0.5, 0.1]
    assert report["ensemble"]["per_panel"] == [0.0] * 4
    assert report["simple"]["per_panel"] == [1, 1, -1, 0.2]
    assert report["single"]["row"] == pytest.approx((0.9**2 + 0.2**2) / 2)
    rows[0]["folds"].pop("simple")
    assert paired(rows) is None
