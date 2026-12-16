from datetime import date
from itertools import product

import pytest

from scripts.analysis import city_resale_volguard as vg
from scripts.analysis.city_registered_volume import trend
from scripts.analysis.city_resale_volpair import articles


def test_strict_order_only():
    rows = [r for r in articles() if r["change_per_mille"] != "-"]
    dec = date(2017, 12, 1)
    assert vg.span({}, rows, dec, date(2018, 2, 14)) == (1, None)
    assert vg.span({}, rows, dec, date(2018, 2, 15)) == (1, 10526)
    assert vg.span({}, rows, date(2017, 9, 1), date(2017, 11, 3)) == (6163, None)


def test_all_december_counts_are_sufficient():
    for n in range(1, 10527):
        for units, days in [
            ([8483, n, 10527, 7361, 11156, 13673], [30, 31, 31, 28, 31, 30]),
            ([n, 10527, 7361, 11156, 13673, 18096], [31, 31, 28, 31, 30, 31]),
        ]:
            assert sum(units[3:]) * sum(days[:3]) > sum(units[:3]) * sum(days[3:])
            assert units[5] * days[2] > units[2] * days[5]
            assert units[4] * days[1] > units[1] * days[4]


def test_monotone_bounds_against_exhaustive_completions():
    for low in product((1, 4), repeat=6):
        bands = [
            (v, v + 2, d) for v, d in zip(low, [31, 30, 31, 30, 31, 28], strict=True)
        ]
        calls = []
        for choices in product((0, 1), repeat=6):
            calls.append(
                trend(
                    [(r[i], r[i], r[2]) for r, i in zip(bands, choices, strict=True)]
                )["steady"]
                == 1
            )
        assert vg.increasing(bands, False) == all(calls)
        assert vg.increasing(bands, True) == any(calls)
    assert not vg.increasing([(1, None, 30)] * 6, False)
    assert vg.increasing([(1, None, 30)] * 6, True)
    assert not vg.increasing([(1, 1, 30)] * 6, True)


def test_guard_is_not_volume_alone():
    a = {"certain": True, "possible": True}
    b = {"certain": False, "possible": True}
    assert vg.signal(True, True, a, a) == "PABCD"
    assert vg.signal(True, False, a, a) == "AD"
    assert vg.signal(True, True, a, b) == "BCD"
    assert vg.signal(False, True, a, b) == ""
    with pytest.raises(ValueError, match="nesting"):
        vg.audit(
            [
                {
                    "origin": "2018-06-12",
                    "cities": {"北京": {"flags": "P", "observed_sign": -1}},
                }
            ],
            ["北京"],
        )
