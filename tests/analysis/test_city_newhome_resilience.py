from datetime import date

import pytest

from scripts.analysis.run_city_newhome_resilience import decide, project


@pytest.mark.parametrize("s", [-1, 1])
def test_symmetric_persistence_and_controls(s):
    f = dict.fromkeys("UQTDZB", -2 * s)
    f["U"] = s
    a = 1000 + s
    ticks = [[a, a]] * 3

    def outcome(values, last):
        v = decide(f, values, last)["forecast_pct"]
        return [v[k] * s for k in "BMNX"]

    assert outcome(ticks, s) == [1, 1, 1, -2]
    assert outcome(ticks, 0) == [-2, -2, 1, -2]
    assert outcome([[a, 1000], *ticks[1:]], s) == [-2, 1, -2, -2]
    assert outcome([[1000, a], *ticks[1:]], s) == [-2] * 4
    assert outcome(ticks[:2], s) == [-2] * 4
    f["D"] = s
    assert outcome(ticks, s) == [-2] * 4


def test_resale_and_newhome_cutoffs():
    m = date(2023, 2, 1)
    w = {"reference_month": "2023-02", "issued_on": "2023-03-16", "cities": {}}
    data = {
        k: {"public_by_day": "2023-03-16", "ticks": {}}
        for k in ["2022-12", "2023-01", "2023-02"]
    }
    cal: dict = {m: (date(2023, 3, 16), {})}
    assert project(cal, w, data) == {}
    with pytest.raises(ValueError, match="unpublished resale"):
        project(cal, {**w, "issued_on": "2023-03-15"}, data)
    data["2023-02"]["public_by_day"] = "2023-03-17"
    with pytest.raises(ValueError, match="unpublished new-home"):
        project(cal, w, data)
