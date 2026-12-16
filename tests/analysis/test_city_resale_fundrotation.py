from fractions import Fraction
from itertools import product

from scripts.analysis import city_resale_fundrotation as model


def test_growth_bounds_enclose_paired_rounding_corners():
    lo, hi = model.growth(("date", (91, 200), (-100, 300)))
    for a, b, c, d in product((-1, 1), repeat=4):
        x, y = 182 + a, 400 + b
        base = Fraction(x * 2000, 1800 + c) + Fraction(y * 2000, 2600 + d)
        assert lo <= (x + y) / base <= hi


def test_relative_share_can_rise_on_developer_decline_alone():
    def row(g):
        return "2021-06-11", (1000, 1200), (g, g)

    buyer = {"2021-04": row(100), "2021-05": row(50)}
    dev = {"2021-04": row(100), "2021-05": row(-200)}
    info = {"issued_on": "2021-06-12", "reference_month": "2021-05"}
    votes = model.rules(model.rotation(buyer, dev, info))
    assert votes["Y"] == 1 and votes["P"] == -1 and votes["B"] == 0
    assert model.rotation(buyer, dev, dict(info, issued_on="2021-06-11")) is None
    assert model.rotation(buyer, {}, info) is None
    revised = {"2023-04": row(20), "2023-03": row(30)}
    assert (
        model.rotation(revised, revised, dict(info, reference_month="2023-04")) is None
    )


def test_control_is_not_masked_by_unavailable_developer_data():
    f = {"A": -1, "N": -2, "D": -1}
    rates = {**model.rules(None), "C": 1}
    out = model.decide(f, 0.2, (999, 1001), rates)
    assert out["C"] == 0.2 and out["B"] == -1
    assert model.decide(f, 0.2, (999, 1000), rates)["C"] == -1
