from datetime import date

import pytest

from scripts.analysis.run_city_dual_brake import decide, slowdown


@pytest.mark.parametrize("s", [1, -1])
def test_local_and_peer_agreement(s):
    f = dict.fromkeys("UQTDZB", s * 2)
    votes = {"甲": -s, "乙": -s, "丙": -s, "丁": -s, "戊": 0}

    def calls(last):
        result = decide(f, "甲", votes, -s, last)
        assert result["peers"] == len(votes) - 1
        return [s * result["forecast_pct"][k] for k in "BMNX"]

    assert calls(s) == [2, 2, -1, 2]
    assert calls(0) == [-1, -1, -1, 2]
    votes["乙"] = 0
    assert calls(-s) == [2] * 4
    votes["己"] = -s
    assert calls(-s) == [2, -1, 2, 2]
    assert decide(f, "甲", {}, -s, 0)["forecast_pct"]["B"] == s * 2


def test_newhome_year_change_and_nonoverlapping_resale_quarters():
    months = [date(2023, i, 1) for i in range(1, 7)]
    data = {str(m)[:7]: {"ticks": {"甲": [998, 1020]}} for m in months}
    cal = {m: (m, {"甲": 100.1}) for m in months}
    data["2023-06"]["ticks"]["甲"][1] = 1019
    assert slowdown(cal, months, data, "甲") == 0
    cal[months[0]][1]["甲"] = 100.2
    assert slowdown(cal, months, data, "甲") == -1
    data["2023-06"]["ticks"]["甲"][1] = 1021
    assert slowdown(cal, months, data, "甲") == 0
