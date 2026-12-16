import pytest

from scripts.analysis.city_resale_backing import actions, select
from scripts.analysis.city_resale_demand import FIELDS


def test_vintage():
    row = {
        **dict.fromkeys(FIELDS, 0),
        FIELDS[-1]: 2,
        "observation_month": "2021-02",
        "public_by_day": "2021-03-16",
    }
    assert select([row], {}, "2021-03-12", "2021-03-16") == [None, None, 0]
    assert select([row], {}, "2021-03-12", "2021-03-17") == [None, "2021-02", -1]
    row[FIELDS[-1]] = 1
    assert select([row], {}, "2021-04-12", "2021-04-12")[-1] == 0
    assert select([row], {}, "2021-05-12", "2021-05-12") == [None, None, 0]
    with pytest.raises(ValueError):
        select([{**row, "public_by_day": "2021-01-02"}], {}, "2021-02-12", "2021-02-12")


@pytest.mark.parametrize("s", [-1, 1])
def test_local_conflict(s):
    seq = [1000] * 6
    probe = [["2018Q2", "spending", -s, s], "2018-05", -s]
    flags = actions(s, seq, probe)
    assert flags["B"] and not flags["C"] and not flags["H"]
    flags = actions(s, [1000 + s] * 6, probe)
    assert flags["P"] and not flags["B"]
    assert actions(s, [1000 - s] * 6, probe)["H"]
    probe[0][2] = 0
    flags = actions(s, seq, probe)
    assert flags["V"] and not flags["B"]
    flags = actions(s, seq, [None, None, -s])
    assert flags["F"] and not flags["V"] and not flags["B"]
    assert not any(actions(0, seq, probe).values())
