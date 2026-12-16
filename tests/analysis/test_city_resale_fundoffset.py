import pytest

from scripts.analysis import city_resale_fundoffset as model


def test_offsets_ignore_inverted_contrasts_and_need_both_sides():
    h = {1: [3] * 24, -1: [-1] * 11}
    assert model.offsets(h, 1) is None
    h[-1].append(-1)
    assert model.offsets(h, -1) == {"B": -2, "P": 3, "H": -1}
    assert model.offsets(h, 0) is None
    h[1].pop()
    assert model.offsets(h, 1) is None
    h[1] = [-3] * 24
    assert model.offsets(h, 1)["B"] == 0


def test_offset_may_reverse_but_never_manufactures_or_erases_coverage():
    f = {"A": 1, "N": 2, "D": 3, "B": -1, "C": 1}
    delta = {"B": -1.5, "P": -1, "H": 2}
    assert model.apply(f, delta) == {
        "N": 2,
        "D": 3,
        "A": 1,
        "B": -0.5,
        "P": 1,
        "H": 3,
        "Y": -1,
        "C": 1,
        "R": -1,
    }
    assert model.apply(dict(f, A=0), delta)["B"] == 0
    assert model.apply(f, None)["B"] == 1


def cell(value, a=1):
    return {
        "votes": {"B": 1},
        "forecast_sign": {"A": a},
        "forecast_pct": dict.fromkeys("ANDCBU", a),
        "observed_pct": value,
    }


def test_one_median_per_month_excludes_disallowed_and_flat_calls():
    cells = {"a": cell(1), "b": cell(4), "c": cell(900), "d": cell(555, 0)}
    h = {1: []}
    model.observe(cells, {"a": "x", "b": "x", "c": "z", "d": "x"}, {"x"}, h)
    assert h[1] == [1.5]


def test_walk_excludes_same_price_month_and_requires_strict_publication():
    def run(day):
        rows = [{"cities": {"a": cell(i), "b": cell(i + 1)}} for i in range(3)]
        schedule = [
            {
                "origin": "2020-01-12",
                "reference_month": "2019-11",
                "target_month": "2020-07",
                "issued_on": "2020-01-12",
                "label_ready": day,
            },
            {
                "origin": "2020-09-12",
                "reference_month": "2020-07",
                "target_month": "2021-03",
                "issued_on": "2020-09-12",
                "label_ready": "2021-04-15",
            },
            {
                "origin": "2020-10-12",
                "reference_month": "2020-08",
                "target_month": "2021-04",
                "issued_on": "2020-10-12",
                "label_ready": "2021-05-15",
            },
        ]
        return model.walk(rows, schedule, {"a": "x", "b": "y"}, {"x"})

    rows = run("2020-08-15")
    assert rows[1]["cities"]["b"]["fit"][:3] == [0, 0, 0]
    assert rows[2]["cities"]["b"]["fit"][:3] == [1, 1, 0]
    assert rows[2]["cities"]["a"]["fit"][:3] == [1, 0, 0]
    with pytest.raises(ValueError, match="unpublished"):
        run("2020-10-12")
