"""Distinguish direct evidence and same-month matching, including empty cells."""

from scripts.analysis.city_resale_chainproof import compare, outside, plan


def test_classification_requires_both_quarters_and_prior_only_for_crossings():
    m = {"box": [0.001, 0.01], "joint": [0.002, 0.01]}
    y = {"box": [-0.001, 0.01], "joint": [0.002, 0.01]}
    prior = {"shift": 0.2, "actions": "D"}
    assert plan(-0.1, [m, y], prior, [1000] * 3)["actions"] == "BD"
    assert plan(-0.1, [y, m], prior, [1000] * 3)["actions"] == "PCD"
    assert plan(-0.1, [m, m], None, [1000] * 3)["actions"] == "C"
    assert plan(0, [m, m], prior, [1000] * 3) is None
    assert plan(0.1, [m, m], None, [1000] * 3) is None


def test_no_cross_month_or_cross_sign_pairs_and_month_weights():
    r = {
        "origin": "2020-06",
        "city": "a",
        "a": -1,
        "net": 1,
        "quarter": 2,
        "evidence": "M",
    }
    other = dict(r, city="b", a=-2, evidence="Y", net=-1)
    assert (
        compare([r, dict(other, a=1), dict(other, origin="2021-06")])["direct"] is None
    )
    z = compare(
        [
            r,
            dict(r, city="c"),
            other,
            dict(r, origin="2021-06"),
            dict(other, origin="2021-06", net=1),
        ]
    )
    assert (z["n"], z["months"], z["split"], z["small"]) == (3, 2, 2, 1)
    assert [outside(t) for t in ("2020-06", "2020-07", "2021-05", "2021-06")] == [
        True,
        False,
        False,
        True,
    ]
