from datetime import date

from scripts.analysis.run_city_contract_influence import days, decide, influence
from src.analysis.six_month.contracts import add_months

T = "2025-01-12"


def records(rates):
    table = {}
    for i, v in enumerate(rates):
        m = add_months(date(2024, 7, 1), i)
        table[m] = [{"public_by_day": "2025-01-11", "units": v * days(m, T)}]
    return table


def values(v):
    row = decide(dict.fromkeys("UQTDZB", -2), T, records(v))
    return [row["forecast_pct"][k] for k in "BMNX"]


def test_lone_trough_or_spike_and_uniform_growth():
    assert values([10, 10, 1, 10, 10, 10]) == [-2, -2, -1, -2]
    assert values([10, 10, 10, 10, 10, 20]) == [-2, -2, -1, -2]
    assert values([10, 10, 10, 11, 11, 11]) == [1, 1, -1, -2]
    assert values([10] * 6) == [-2] * 4


def test_double_deletion_can_eliminate_single_month_advantage():
    assert values([10, 10, 1, 10, 10, 20]) == [1, -2, -1, -2]


def test_uncertain_or_unavailable_months_cannot_be_ignored():
    data = records([10, 10, 10, 11, 11, 11])
    first = data[date(2024, 7, 1)]
    first.append({"public_by_day": T, "units": 9000})
    _, base = influence(data, T)
    assert base and base["both"]
    first[-1].update(public_by_day="2025-01-11", verification="indexed")
    assert influence(data, T)[1] is None
    _, direct = influence(data, T, True)
    assert direct and direct["both"]
    first[0]["public_by_day"] = T
    assert influence(data, T, True) == (None, None)


def test_no_change_if_disagreement_or_already_positive():
    data = records([10] * 3 + [20] * 3)
    for x in (-2, 2):
        f = dict.fromkeys("UQTDZB", x)
        f["D"] = 2
        assert decide(f, T, data)["forecast_pct"]["N"] == x
        assert decide(f, T, None)["forecast_pct"]["B"] == x
