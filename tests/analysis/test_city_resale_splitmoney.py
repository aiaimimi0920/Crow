from datetime import date

from scripts.analysis.city_resale_splitmoney import decide, window
from src.analysis.six_month.contracts import add_months


def records(m):
    return {
        add_months(m, -j): (
            add_months(m, 1 - j).replace(day=12),
            -10 if j < 3 else 5,
            2,
        )
        for j in range(6)
    }


def test_exclude_same_day():
    m = date(2019, 6, 1)
    data = records(m)
    assert window(data, "2019-07-12")["state"] == "incomplete"
    assert window(data, "2019-07-13")["flags"] == "HD"
    assert window(data, "2019-09-13")["state"] == "stale"


def test_scope_breaks_and_rounding():
    assert window(records(date(2025, 2, 1)), "2025-03-13")["state"] == "scope_break"
    m = date(2019, 6, 1)
    data = records(m)
    data[m] = (date(2019, 7, 12), -1, 2)
    assert window(data, "2019-07-13")["flags"] == "D"
    flat = {k: (v[0], -10, 2) for k, v in data.items()}
    assert window(flat, "2019-07-13")["flags"] == "H"


def test_controls():
    assert decide("PS", "HD", "HD") == "PHDASYQ"
    assert decide("PS", "H", "") == "HA"
    assert decide("S", "HD", "HD") == "SY"
    assert decide("", "HD", "") == "Y"
    assert decide("PS", "", "HD") == "AQ"
