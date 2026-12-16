from datetime import date
from itertools import product

import pytest

from scripts.analysis.city_resale_twinbase import decisions, local, summary


@pytest.mark.parametrize("d", [-1, 1])
def test_exhaustive_groups_and_attribution(d):
    cells = {}
    for c, l, y in product((-1, 0, 1), repeat=3):
        f, group = decisions(
            l, c, (d, 0, 0), {str(d): {"size": 13, "aligned": 7, "pair": 2}}
        )
        assert (f["P"] != l) == (l == -d and c == d)
        assert (f["I"] != l) == (l == d)
        assert (f["D"] != c) == (c == d)
        f.update(N=l, L=l)
        cells[(c, l, y)] = {
            "forecast_pct": f,
            "forecast_sign": {k: (v > 0) - (v < 0) for k, v in f.items()},
            "observed_pct": y,
            "observed_sign": y,
            "group": group,
        }
    z = summary([{"cities": cells, "reference_month": "2023-03"}])
    assert len(z["attribution"]["cells"]) == 9
    assert z["moves"]["D"]["n"] == z["moves"]["I"]["n"] == 9
    assert z["moves"]["P"]["n"] == 3


def test_no_market_trigger_only_control():
    f, g = decisions(-1, 1, (1, -1, 0), {"1": {"size": 13, "aligned": 7, "pair": 1}})
    assert g is None and f["B"] == 0.5 and f["P"] == f["A"] == -1
    assert decisions(-1, 1, None, {})[0]["B"] == -1


def test_local_trigger_and_availability():
    cal = {
        date(2015, x, 1): (date(2015, x + 1, 18), {"甲": v})
        for x, v in enumerate([1004, 1002, 999], 1)
    }
    assert local(cal, date(2015, 3, 1), "2015-04-18", "甲") < 0
    with pytest.raises(ValueError, match="unpublished"):
        local(cal, date(2015, 3, 1), "2015-04-17", "甲")
