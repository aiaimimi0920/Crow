from datetime import date
from fractions import Fraction

import pytest

from scripts.analysis.city_resale_relbreak import (
    audit,
    record,
    relative,
    triggers,
    visible,
)


def test_leave_one_out_exact_and_strict():
    assert relative({"a": 7, "b": 6, "c": 9}, "a") == Fraction(14, 15)
    assert not record([2] * 13, 1)
    assert not record([2] * 12 + [1], -1)
    assert record([2] * 12 + [Fraction(999, 1000)], -1)
    with pytest.raises(ValueError):
        record([2] * 12, -1)


@pytest.mark.parametrize("h", [1, -1])
def test_symmetry_and_majority_counting_zero(h):
    rows = [dict.fromkeys("abcd", 1000) for _ in range(14)]
    rows[-3] = dict.fromkeys("abcd", 1000 + h * 5)
    rows[-1]["a"] -= h
    s = dict.fromkeys("abcd", h)
    s["d"] = 0
    assert triggers(rows, s) == {"a": "PABCD"}
    s["c"] = 0
    assert triggers(rows, s) == {}
    with pytest.raises(ValueError):
        triggers(rows[1:], s)


def test_market_can_set_a_record_without_local_outperformance():
    rows = [dict.fromkeys("abc", 1000) for _ in range(14)]
    rows[-3] = dict.fromkeys("abc", 995)
    rows[-1] = dict.fromkeys("abc", 1002)
    assert triggers(rows, dict.fromkeys("abc", -1)) == dict.fromkeys("abc", "BC")


def test_incomplete_and_late_peer_history():
    m = date(2024, 2, 1)
    cal = {m: (date(2024, 3, 15), {"a": 999})}
    assert visible(cal, m, date(2024, 3, 15), ["a"]) is None
    with pytest.raises(ValueError, match="unpublished"):
        visible(cal, m, date(2024, 3, 14), ["a"])


def test_prior_capture_not_credited_to_j():
    def cell(y, j, arm):
        f = {"U": -1, "J": j}
        for a in "PABCD":
            f["U" + a] = 1 if a in arm else -1
            f[a] = 1 if a in arm else j
        return {
            "forecast_pct": f,
            "forecast_sign": f,
            "observed_pct": y,
            "observed_sign": y,
            "minority": y > 0,
            "local_flags": arm,
        }

    cells = {"a": cell(1, 1, "PC"), "b": cell(-1, -1, "C")}
    seq = [{"origin": "2020-01-12", "cities": cells}]
    u, j = [audit(seq, cells, base) for base in "UJ"]
    assert u["expected"] == 0 and u["split"]["followed"]["net"] == 1
    assert j["ledger"] == [] and j["arms"]["P"]["net"] == 0
