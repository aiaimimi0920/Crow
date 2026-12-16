from fractions import Fraction

from scripts.analysis.city_resale_zoneturn import (
    change,
    compare,
    compare_sales,
    signals,
    vote,
)


def report(m, day):
    return {
        "observation_month": m,
        "public_by_day": day,
        "investment": {k: [100, 50, 5, 4] for k in "AECW"},
        "sales": {k: [100, 0, 100, 10] for k in "AECW"},
    }


def test_only_adjacent_and_public():
    old = report("2016-03", "2016-04-15")
    now = report("2016-04", "2016-05-10")
    assert compare(now, {"2016-03": old}, "2016-05-12") == ("ok", old)
    assert compare(now, {"2016-02": old}, "2016-05-12")[0] == "missing_prior"
    old["public_by_day"] = "2016-05-12"
    assert compare(now, {"2016-03": old}, "2016-05-12")[0] == "missing_prior"


def test_no_rollover_or_revised_regions():
    old = report("2015-11", "2015-12-10")
    now = report("2015-12", "2016-01-15")
    now["investment"]["N"] = [1, 1, 1, 1]
    assert compare(now, {"2015-11": old}, "2016-02-01")[0] == "scope_break"
    assert (
        compare(report("2016-01", "2016-02-12"), {"2015-12": now}, "2016-02-25")[0]
        == "year_break"
    )
    assert (
        compare({**now, "investment": None}, {}, "2016-02-25")[0] == "missing_current"
    )


def test_rounding_edges():
    assert vote((2, 4, 2, 2)) == {"P": 0, "A": 1, "B": 1}
    assert vote((-2, -4, -1, -3)) == {"P": -1, "A": -1, "B": 0}
    assert vote((1, 5, 0, 5))["P"] == 0


def test_rotate_and_no_sign_constraint():
    old = report("2016-03", "2016-04-15")
    now = report("2016-04", "2016-05-10")
    now["sales"]["E"] = [200, -4, 210, 6]
    assert change(now, old, "E") == (-4, -4, 0, -4)
    q = signals(now, old)
    assert q["E"]["P"] == q["W"]["D"] == -1
    assert q["E"]["C"] == 0


def test_two_table_exposure_and_matching():
    def cell(flags, y):
        return {"forecast_sign": {"J": 1}, "flags": flags, "observed_sign": y}

    cells = {"a": cell("PA", -1), "b": cell("A", 1), "c": cell("A", -1)}
    seq = [{"cities": cells, "plans": {"report": k, "prior": k - 1}} for k in (1, 2)]
    expected, excluded, weights = compare_sales(seq, cells)
    assert expected == Fraction(2, 3) and excluded == {-1: 2, 1: 2}
    assert weights == {0: 1, 1: 2, 2: 1}
