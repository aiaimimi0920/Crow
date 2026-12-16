from calendar import monthrange
from datetime import date

import pytest

from scripts.analysis import city_resale_signedrelease as model
from scripts.analysis.city_registered_volume import Record


def test_rotation_counts_all_offsets():
    p = model.rotations([(True, 1), (False, -1), (False, 1)])
    assert p == [1, 1, -1]
    assert model.distribution([p, [1, -1]]) == {"net": 2, "n": 6, "ge": 2}
    assert model.distribution([p, []]) is None


def test_available_after_initial_not_backfilled():
    data = {}
    cal = {}
    for j in range(1, 8):
        m = date(2024, j, 1)
        day = date(2024, j + 1, 14)
        data[m] = [
            Record(m, m.replace(day=monthrange(2024, j)[1]), day, 10 if j <= 4 else 100)
        ]
        cal[m] = {"public_by_day": str(day), "ticks": {"北京": [995], "广州": [995]}}
    t = "2024-08-12"
    info = {"origin": t, "issued_on": "2024-08-16"}
    p, v = model.flags(data, data, cal, "北京", info)
    assert v["restated"] and not p["B"] and p["P"]
    data[date(2024, 7, 1)] = [
        Record(date(2024, 7, 1), date(2024, 7, 31), date(2024, 8, 11), 100)
    ]
    q, _ = model.flags(data, data, cal, "广州", info)
    assert q["C"] and q["Y"] and not q["B"]
    assert model.flags(data, data, cal, "北京", info)[0]["B"]
    with pytest.raises(ValueError, match="inverted"):
        model.flags(data, data, cal, "北京", {"origin": t, "issued_on": "2024-08-11"})
