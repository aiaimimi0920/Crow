from datetime import date

import pytest

from scripts.analysis.city_resale_edgefront import (
    ceiling,
    dominates,
    horizons,
    select,
    stable,
)


def test_partial_order_not_a_lexicographic_sort():
    assert not dominates((2, 2), (2, 2), 1)
    assert not dominates((3, 1), (2, 2), 1)
    assert dominates((2, 1), (2, 2), -1)


def test_persistent_must_have_changed_at_q_and_never_reverted():
    def row(seq):
        return {"forecast_pct": dict(zip("UQTDZXN", seq, strict=True))}

    z = stable({"a": row([1] + [-1] * 6), "b": row([1, -1, 1, -1, -1, -1, -1])})
    assert z[1] == {"a"}
    votes = dict.fromkeys("abcde", (1, -1))
    votes["x"] = (1, 1)
    data = dict.fromkeys("abcd", (2, 2, 2))
    data.update(x=(1, 1, 1), e=(2, 2, 0))
    y = select(votes, set(votes), "x", 1, data, z)
    assert y["actions"] == "PC"
    assert y["counts"] == {"P": [4, 4], "C": [5, 5], "B": [0, 0], "D": [1, 4]}


def test_missing_prices_and_late_release_never_become_inputs():
    w = {"reference_month": "2020-12", "issued_on": "2021-01-15"}
    cal = {date(2020, i, 1): (date(2021, 1, 16), {"x": 1000}) for i in range(1, 13)}
    with pytest.raises(ValueError, match="unpublished"):
        horizons(w, cal, {"x"})
    assert not horizons(w, cal, {"x", "y"})


def test_ceiling_includes_ties_and_removes_overlap():
    def entry(v, t="2018-01-12"):
        return {"net": v, "origin": t, "counts": {"P": [3, 4]}}

    g = {
        "eligible": {
            k: [entry(1), entry(-1), entry(1, "2015-02-12")]
            for k in ("primary", "other48", "market16")
        }
    }
    assert ceiling([g, g]) == {"levels": 1, "best_min_net": 0}
