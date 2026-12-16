from datetime import date

import pytest

from scripts.analysis.city_pmi_history_bounds import bounds, exclusion, historical
from scripts.analysis.city_pmi_return import market, phase, project


def test_phase_separates_old_support_from_new_and_flat():
    for s in (-1, 1):
        assert phase(s, s, s) == "return"
        assert phase(s, -s, s) == "fresh"
        assert phase(s, 0, s) == "fresh"
        assert phase(s, s, 0) == "unsupported"
        assert phase(s, s, -s) == "unsupported"


def test_fraction_includes_flat_and_excludes_target():
    row = {
        "reference_month": "2020-01",
        "issued_on": "2020-02-20",
        "cities": {"甲": {"forecast_pct": {"N": 2}}},
    }
    src = {"primary": {s: {"windows": [row]} for s in ("initial", "revision")}}
    m = date(2020, 1, 1)
    ticks = {"乙": [999], "丙": [999], "丁": [1000]}
    peers = {m: {"public_by_day": "2020-02-20", "ticks": ticks}}

    def predicted():
        return market(src, peers)["primary"]["initial"]["windows"][0]["cities"]["甲"][
            "forecast_pct"
        ]["N"]

    assert predicted() == -1
    ticks["丙"] = [1000]
    assert predicted() == 2
    ticks["甲"] = [999]
    with pytest.raises(ValueError, match="comparison cities"):
        predicted()
    del ticks["甲"]
    peers[m]["public_by_day"] = "2020-02-21"
    with pytest.raises(ValueError, match="unpublished market"):
        predicted()


def test_no_consensus_needed_and_previous_price_clock_checked():
    cal = {
        date(2020, j, 1): {
            "public_by_day": f"2020-0{j + 1}-15",
            "ticks": {"甲": [1001]},
        }
        for j in range(1, 5)
    }
    cell = {"forecast_pct": {"N": 2, "U": 2, "D": 2}, "local": True}
    w = {
        "2020-05-12": {
            "reference_month": "2020-03",
            "issued_on": "2020-05-12",
            "cities": {},
        },
        "2020-06-12": {
            "reference_month": "2020-04",
            "issued_on": "2020-06-12",
            "cities": {"甲": cell},
        },
    }
    got = project(w, cal)[1]["cities"]["甲"]["forecast_pct"]
    assert got["B"] == -1 and got["P"] == 2
    cal[date(2020, 3, 1)]["public_by_day"] = "2020-05-13"
    with pytest.raises(ValueError, match="unpublished price"):
        project(w, cal)


def test_later_columns_can_only_exclude_and_never_fill_missing():
    assert len(historical()) == 35
    hs = {date(2016, j, 1): (500, 500) if j <= 3 else (502, 501) for j in range(1, 7)}
    t = "2016-07-12"
    assert exclusion(hs, t) == {"excluded": True, "delta": [2, 1]}
    rows = {t: {"n": 20, "net": -14}, "2016-08-12": {"n": 3, "net": 1}}
    g = bounds(rows, hs)
    assert g["unrestricted"] == [-14, 1] and g["conditional"] == [0, 1]
    assert g["remaining"] == 3
    for j in (5, 6):
        hs[date(2016, j, 1)] = (502, 502)
    g = bounds(rows, hs)
    assert g["remaining"] == 23 and not g["months"][t]["excluded"]
    assert g["months"]["2016-08-12"]["delta"] is None
