from datetime import date

import pytest

from scripts.analysis.city_resale_tailfade import decision, events, panel, year_votes
from src.analysis.six_month.contracts import add_months


def test_newer_direction_cancels_prior_and_parent_changes_are_excluded():
    old = {"h": -1, "long": True}
    new = {"h": 1, "long": True}
    assert decision([None, new, old], 1, 999, False) is None
    assert decision([old], 1, 999, True) is None
    z = decision([None, None, old], 1, 1000, False)
    assert z["actions"] == "PBCD" and z["age"] == 2
    assert decision([new], -1, 999, False)["actions"] == "BD"
    assert decision([dict(old, long=False)], 1, 999, False)["actions"] == "CD"


@pytest.mark.parametrize("h", (-1, 1))
def test_year_is_before_event_and_excludes_held_city(h):
    pools = [set(range(9)), set(range(9, 17))]
    data = {k: [1000 + h] * 12 for k in range(17)}
    data[1] = [1000] * 12
    assert year_votes(data, h, pools, 0) == [[7, 8], [8, 8]]
    end = date(2021, 12, 1)
    cal = {}
    for j in range(-14, 1):
        m = add_months(end, j)
        cal[m] = m, {k: 1000 + h * (k + 1 if j <= -3 else -50) for k in range(17)}
    assert events(cal, end, pools)[0]["long"]
    del cal[add_months(end, -14)]
    assert not events(cal, end, pools)[0]["long"]
    cal[add_months(end, -4)] = add_months(end, 1), cal[end][1]
    with pytest.raises(ValueError, match="late price"):
        panel(cal, end, 6, set.union(*pools))
