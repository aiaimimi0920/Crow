import pytest

from scripts.analysis.city_resale_ferngrid import parts, summarize


def test_parallel_shifts_do_not_count_as_interaction():
    assert parts({"E": 8, "FR": 6, "SR": 3, "FT": 2, "ST": -1}) == [5, 2, 3, 0]
    assert parts({"E": 2, "FR": 2, "SR": -1, "FT": 0, "ST": 1}) == [3, 0, 1, 2]


def test_no_counterfactual_preserves_unmatched_units():
    outside = {"endpoints": [1, 0], "net": -1, "grid": None}
    v = summarize([outside], {}, 4)
    assert v["study"] is None and v["total"] == v["excluded"] == -1


def test_panel_expectation_and_contiguous_blocks():
    rows = [
        {
            "origin": t,
            "endpoints": [1, 0],
            "net": 1,
            "adverse": -1,
            "delta": -1.0,
            "truth": [1, 0],
            "names": ["0", "1"],
            "grid": {
                "FR": [0.3, 0.9],
                "FT": [0.3, 0.4],
                "SR": [0.1],
                "ST": [0.4],
                "E": [0.6],
            },
        }
        for t in ("2019-12-12", "2020-01-12", "2020-06-12")
    ]
    v = summarize(rows, {"hits": 2, "mae": 2.0, "coverage": 9}, 10)["study"]
    assert v["drop_six"][0] == 1
    assert v["cells"]["FR"]["hits"] == 3.5
    assert v["cells"]["FR"]["mae"] == pytest.approx(1.85)
    assert v["effects"]["net"] == [3, 1.5, 0.75, 0.75]
