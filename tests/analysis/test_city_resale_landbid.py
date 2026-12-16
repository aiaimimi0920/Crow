"""Separate scopes, months and release clocks before testing consecutive changes."""

import json

from scripts.analysis.city_resale_landbid import apply, change, trend
from scripts.analysis.run_city_resale_landbid import REPORTS, ROOT, SOURCE, band, parse


def test_touching_intervals_are_not_moves():
    assert not change(band("3.4"), band("3.5"))
    assert change(band("3.45"), band("3.5")) == 0
    assert change(band("3.44"), band("3.5")) == 1
    assert change(band("3.60"), band("3.45")) == -1


def test_data_and_scope():
    r = json.loads((ROOT / REPORTS).read_bytes())["reports"]
    data = parse(r, json.loads((ROOT / SOURCE).read_bytes()))
    assert not trend(data, "2023-08-12", "2023-08-12")
    assert not trend(data, "2022-10-12", "2022-10-12", relaxed=True)
    t = "2025-05-12"
    assert trend(data, t, t) == (300, 1, 1)
    assert not trend(data, t, data["2025-03"]["ready"])
    assert trend(data, "2021-11-12", "2021-11-12", relaxed=True) == (100, -1, -1)
    assert not trend(data, "2021-11-12", "2021-11-12")


def test_local_opposition_and_last_move():
    a = apply(1, [1010, 1000, 999], (100, -1, -1), None, None)
    assert a["B"] == -0.5 and a["Q"] == 1
    b = apply(-1, [1000, 1000, 1001], (300, 1, 0), None, None)
    assert b["B"] == -1 and b["O"] == 0.5
