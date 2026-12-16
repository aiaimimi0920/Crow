"""A later edition must not silently replace a missing comparable week."""

from fractions import Fraction

from scripts.analysis.city_resale_gjshift import bounds, select


def test_cut_and_order():
    seq = [
        {"code": str(i), "vendor": "a", "end": f"2022-04-{i:02}", "ready": r}
        for i, r in ((15, "2022-04-18"), (22, "2022-04-25"), (29, "2022-05-01"))
    ]
    cut = "2022-05-12"
    assert select(seq, cut) == seq
    assert not select(seq, "2022-05-01")
    seq[1]["vendor"] = "b"
    assert not select(seq, cut)
    seq[1]["vendor"] = "a"
    seq[1]["ready"] = seq[-1]["ready"]
    assert not select(seq, cut)


def test_same_early_endpoint_in_denominator():
    a = dict.fromkeys("WCB", 15)
    b = dict.fromkeys("WCB", 14)
    assert (
        bounds(10, 30, a, b)
        == [[Fraction(38 * 15, 21 * 14), Fraction(42 * 15, 19 * 14)]] * 3
    )
    assert bounds(10, 10, a, b) is None
    assert bounds(0, 20, a, b) is None
