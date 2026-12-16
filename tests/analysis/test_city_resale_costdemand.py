import pytest

from scripts.analysis.city_resale_costdemand import confirm


@pytest.mark.parametrize(
    "area,deposit,tag,b,y,p",
    [
        (-1, -1, "confirmed", -1, -1, -1),
        (1, 1, "opposed", 0, 0, 0),
        (0, -1, "mixed", 0, 0, -1),
        (-1, None, "missing", 0, -1, 0),
    ],
)
def test_demand_confirmation_cannot_flip_or_invent_a_rate_vote(
    area, deposit, tag, b, y, p
):
    row = {
        "observation_month": "2014-03",
        "residential_yoy_tenths": area,
        "deposit_yoy_tenths": deposit,
    }
    old = {"votes": {"B": -1, "Y": -1}}
    ev = confirm(old, row)
    assert ev["votes"] == {"B": b, "C": -1, "Y": y, "P": p, "H": b}
    assert ev["tag"] == tag and old["votes"]["B"] == -1


def test_price_only_control_can_fire_without_rates():
    row = {
        "observation_month": "2014-03",
        "residential_yoy_tenths": 1,
        "deposit_yoy_tenths": 1,
    }
    old = {"votes": {"B": 0, "Y": 1}}
    assert confirm(old, row)["votes"] == {"B": 0, "C": 0, "Y": 0, "P": 0, "H": 1}
    assert not any(confirm(old, None)["votes"].values())
