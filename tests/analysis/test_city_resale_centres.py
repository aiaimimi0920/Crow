import pytest

from scripts.analysis.city_resale_centres import ROSTER, actions, random_pick
from src.analysis.six_month.contracts import HOLDOUT_CITIES


def test_roster():
    assert len(ROSTER) == 34
    assert not ROSTER.intersection(HOLDOUT_CITIES)


@pytest.mark.parametrize("s", [-1, 1])
def test_local_match(s):
    survey = ["2022Q4", "spending", -s, s]
    a = actions("武汉", s, s, survey, -s)
    b = actions("温州", s, s, survey, -s)
    assert a["B"] and b["O"] and a["M"] and b["M"]
    assert not b["B"] and not a["O"]
    assert not actions("武汉", s, -s, survey, -s)
    assert not actions("武汉", s, s, None, -s)
    assert not actions("武汉", s, s, survey, 0)["M"]


def test_fixed_quota():
    pools = {("a", 1): [(True, 1), (False, -1), (False, -1)], ("a", -1): [(True, 1)]}
    z = random_pick(pools)
    assert z["expected"] == pytest.approx(2 / 3)
    assert z["actual"] == 2 and z["mixed"] == 1
    assert random_pick({})["expected"] == 0
