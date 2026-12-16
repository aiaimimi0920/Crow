import csv
from collections import Counter
from datetime import date

import pytest

from scripts.analysis.city_pmi import load
from scripts.analysis.city_pmi_dated import (
    SOURCE,
    corroborate,
    dated,
    distribution,
    exact,
)
from scripts.analysis.run_city_pmi_dated import revise


def test_late_stamp_and_second_copy():
    d = dated()
    assert d[date(2019, 4, 1)]["public"] == date(2019, 6, 12)
    assert d[date(2022, 11, 1)]["public"] == date(2022, 12, 5)
    assert d[date(2024, 2, 1)]["public"] == date(2024, 3, 18)
    r = next(csv.DictReader(SOURCE.read_text(encoding="utf-8").splitlines()))
    first = load()[date(2018, 1, 1)]
    with pytest.raises(ValueError, match="conflicting"):
        corroborate({**r, "services_jobs": "40.0"}, first)
    with pytest.raises(ValueError, match="stamp"):
        corroborate({**r, "url_day": "2018-02-01"}, first)


def test_weighted_offsets_and_subsets():
    hits = [(2, -1), (0, 1), (0, 0), (0, 0)]
    flags = [True, False, True, False]
    assert distribution(flags, hits, False) == Counter({(2, -1): 2, (0, 1): 2})
    assert sum(distribution(flags, hits, True).values()) == 6
    series = {
        f"{2018 + i}-02-12": {"points": v, "active": flags[i]}
        for i, v in enumerate(hits)
    }
    assert exact(series, "month")["at_least"] == {
        "initial": 2,
        "revision": 4,
        "both": 2,
    }
    assert exact(series, "year")["total"] == 1


def test_second_date_cannot_create_a_late_vote_or_skip_coverage():
    c = {
        "forecast_pct": {"U": 1, "N": 1, "L": -0.5, "C": -0.5, "H": -0.5},
        "forecast_sign": {"N": 1, "L": -1},
    }
    visible = {"visible": True, "active": True}
    late = {"visible": False, "active": False}
    z = revise(c, late, visible, True)["forecast_sign"]
    assert z["D"] == z["prior"] == z["M"] == 1 and z["H"] == -1
    z = revise(c, visible, late, False)["forecast_sign"]
    assert z["D"] == z["L"] == -1 and z["prior"] == z["now"] == 1
