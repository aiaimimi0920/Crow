from collections import Counter
from datetime import date

from scripts.analysis.city_resale_slicespan import contrast, cumulative, segment
from scripts.analysis.run_city_resale_slicespan import distinct


def test_segment_includes_december_and_cancels_same_year():
    dec = date(2018, 12, 1)
    june = date(2019, 6, 1)
    sept = date(2018, 9, 1)
    march = date(2019, 3, 1)
    q = {d: Counter({d: 1}) for d in [dec, june, sept, march]}
    assert segment(q, june, 6) == {june: 1}
    assert segment(q, march, 6) == {march: 1, dec: 1, sept: -1}
    assert segment(q, dec, 12) == {dec: 1}
    assert segment(q, march, 12) is None


def test_scope_break_in_first_month_is_permitted():
    assert contrast(date(2024, 5, 1), {}, {}, {}, 6)["state"] == "scope_break"
    assert contrast(date(2024, 6, 1), {}, {}, {}, 6)["state"] == "incomplete"


def test_same_day_is_excluded():
    m = date(2018, 12, 1)
    day = date(2019, 1, 11)
    assert cumulative({m: (day, {"ytd": 1})}, day) == ({}, {})


def test_disjoint_requires_six_months_even_when_q_not_acted():
    c = {"forecast_sign": {"L": 1, "P": -1}}
    seq = [
        {
            "evidence": {"spans": {"Q": {"state": "conflict" if i == 6 else "agree"}}},
            "cities": {"k": {**c, "i": i}},
        }
        for i in range(13)
    ]
    assert [r["i"] for r in distinct(seq)] == [0, 12]
