from datetime import date

import pytest

from scripts.analysis.city_resale_loadwave import audit, flags, segments

BROAD = {"cities": 10, "positive": 6, "raw": [10, 2]}
NARROW = {**BROAD, "raw": [9, 2]}


def test_dispersed_boundary_and_mutually_exclusive_phases():
    assert flags(True, BROAD, True, True, False) == "PACD"
    assert flags(True, NARROW, False, False, True) == "PBD"
    assert flags(True, NARROW, True, False, True) == "PBCD"
    assert flags(True, NARROW, True, False, False) == "CD"
    with pytest.raises(ValueError, match="incompatible"):
        flags(True, BROAD, True, True, True)


def test_no_expansion_for_nonmajority_missing_or_down():
    assert flags(True, {**NARROW, "positive": 5}, True, False, False) == ""
    assert flags(False, NARROW, True, False, False) == ""
    assert flags(True, None, True, False, False) == ""


def test_transitive_overlap_across_clocks_and_nonoverlapping_adjacent_months():
    ts = ["2018-11-12", "2018-01-12", "2018-06-12", "2019-05-12", "2018-06-12"]
    periods, index = segments(ts)
    assert periods == [["2018-02", "2019-05"], ["2019-06", "2019-11"]]
    assert [index[t] for t in ts] == [0, 0, 0, 1, 0]


def test_keep_negative_episode_and_count_increment_only_once():
    def row(y, actions, sign):
        return {
            "origin": f"{y}-01-12",
            "cities": {"x": {"flags": actions, "observed_sign": sign}},
        }

    seq = [
        row(2018, "PACD", -1),
        row(2019, "PBCD", -1),
        row(2020, "PBD", 1),
        row(2021, "CD", 1),
    ]
    cal = {
        date(y, m, 1): (None, {"x": 999 if y < 2020 else 1001})
        for y in range(2018, 2021)
        for m in range(2, 8)
    }
    z = audit(seq, ["x"], cal, segments(w["origin"] for w in seq[:3]))
    assert z["total"]["drop_two"] == -1
    assert z["total"]["adverse"] == 1
    assert z["extra"] == {"C": 0, "C_n": 2, "D": -1, "D_n": 1}
