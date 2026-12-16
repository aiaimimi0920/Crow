"""Early resale turnover clock, units, missingness and control arms."""

import pytest

from scripts.analysis.city_resale_pulse import apply, select, signals
from scripts.analysis.city_resale_pulse_source import (
    FIELDS,
    HEADER,
    TITLE,
    facts,
    percentage,
)


def edition(m=2, day=10):
    stamp = f"2018-02-{day:02d}"
    return {
        **dict.fromkeys(
            ("issued", "date", "linked", "created", "modified", "visible"), stamp
        ),
        "month": m,
        "rows": {"北京": [1, 2, 3, 4, 5]},
        "status": "candidate",
        "id": str(day),
    }


def test_rank_observation_before_report_day_and_exclude_missing_clocks():
    a = edition(2, 5)
    b = edition(1, 10)
    c = {**edition(), "status": "missing_clock"}
    assert select({"fields": FIELDS, "reports": [b, a, c]}) == {"2018-02": a}
    with pytest.raises(ValueError, match="late"):
        select({"fields": FIELDS, "reports": [{**a, "modified": "2018-02-12"}]})


def test_units_and_na():
    s = TITLE + " " + HEADER + " 北京 1,000 (5.0) 0 NA 2,711.5 资料来源"
    assert facts(s) == {"北京": [1000, -50, 0, None, 27115]}
    with pytest.raises(ValueError):
        percentage("2,7.0")


def test_peer_median_and_zero_area():
    data = {i: [10, 30, 1, 20, 10] for i in range(4)}
    data[4] = [5, 10, 1, 5, -2]
    data[5] = [0, -999, 1, -1, -1]
    data[6] = [8, 1, 1, None, 10]
    v = signals(data)
    assert v[4] == {"B": -1, "D": 0, "R": -1, "Y": -1, "C": -1}
    assert v[0]["B"] == 0 and set(v) == set(range(5))
    del data[1]
    assert not signals(data)


def test_lag_is_separate_and_price_must_confirm():
    assert apply(2, {}, -1, 999)["P"] == -1
    assert apply(2, {}, -1, 999)["B"] == 2
    v = {"B": -1}
    assert apply(2, v, 0, 1000)["L"] == 2
    assert apply(2, v, 0, 999)["L"] == -1
    assert set(apply(0, v, -1, 999).values()) == {0}
