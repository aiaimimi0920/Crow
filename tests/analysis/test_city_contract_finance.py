from datetime import date
from itertools import product

import pytest

from scripts.analysis.city_contract_finance import credit, evidence, flags
from scripts.analysis.run_city_contract_finance import breakdown, decide
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("start", range(1, 13))
def test_ytd_bounds_against_monthly_differences(start: int) -> None:
    months = [str(add_months(date(2024, start, 1), j))[:7] for j in range(7)]
    data = {
        m: {"state": "usable", "loan": int(m[-2:]) ** 2, "public_by_day": "2025-08-01"}
        for m in months
    }
    bounds = credit(data, "深圳", months, "2025-08-02")
    trials = []
    for perturb in product((-1, 1), repeat=7):
        ytd = [2 * data[m]["loan"] + perturb[i] for i, m in enumerate(months)]
        inc = [
            ytd[i] - (0 if months[i].endswith("-01") else ytd[i - 1])
            for i in range(1, 7)
        ]
        trials.append((sum(inc[:3]), sum(inc[3:])))
    assert bounds["before"] == [min(trials)[0], max(trials)[0]]
    assert bounds["after"] == [min(t[1] for t in trials), max(t[1] for t in trials)]
    assert (bounds["before"][1], bounds["after"][0]) in trials
    assert credit(data, "深圳", months, "2025-08-01")["state"] == "gap"
    if start >= 7:
        assert credit(data, "北京", months, "2025-08-02")["state"] == "scope"


def test_hidden_intermediate_month_and_required_year_end() -> None:
    months = [str(add_months(date(2024, 8, 1), j))[:7] for j in range(7)]
    data = {
        m: {"state": "usable", "loan": 100, "public_by_day": "2025-03-11"}
        for m in months
    }
    data["2024-10"]["state"] = "monthly"
    q = credit(data, "深圳", months, "2025-03-12")
    assert q["state"] == "usable" and not q["complete"]
    data["2024-12"]["public_by_day"] = "2025-03-12"
    assert credit(data, "深圳", months, "2025-03-12")["state"] == "gap"


def test_conflicting_contracts_and_zero_lower_bound() -> None:
    loan = {"state": "usable", "before": [10, 12], "after": [24, 26], "complete": True}
    old = [100, 110, 63]
    assert flags([old, [150, 199, 61]], loan)["B"]
    tied = flags([old, [150, 200, 61]], loan)
    assert tied["M"] and tied["total"] and not tied["B"]
    assert not flags([old, [150, 151, 61]], {**loan, "before": [0, 2]})["B"]


def test_new_report_cannot_shift_fixed_quarters() -> None:
    units = {
        date(2025, j, 1): [
            {"public_by_day": "2025-09-11", "units": j, "verification": "direct"}
        ]
        for j in range(2, 9)
    }
    units[date(2025, 7, 1)][0]["public_by_day"] = "2025-09-12"
    t = "2025-09-12"
    assert evidence("北京", t, t, units, {})["units"] is None
    r = evidence("北京", t, "2025-09-15", units, {})
    assert r["end"] == "2025-07" and r["units"][1][0] == 18
    assert r["votes"]["volume"] and not r["votes"]["paired"]


def test_no_reversal_without_consensus_and_no_double_count() -> None:
    f = dict.fromkeys("UQTDZB", -1)
    old = {"eligible": False, "forecast_pct": {**f, "N": -1, "X": -1}}
    info = {
        "votes": {"M": True, "B": True, "paired": True},
        "units": [],
        "loan": {"state": "usable"},
    }
    assert decide(f, old, info)["forecast_pct"]["B"] == -1
    c = decide(f, {**old, "eligible": True}, info)
    assert c["forecast_pct"]["B"] == 0.5
    rows = [
        {"origin": f"2025-0{j}-12", "cities": {"北京": {**c, "observed_sign": 1}}}
        for j in range(1, 5)
    ]
    assert breakdown(rows, "北京")["drop_best"] == 0
