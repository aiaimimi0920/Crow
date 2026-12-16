from datetime import date

import pytest

from scripts.analysis.city_resale_creditspread import rotation, signal
from scripts.analysis.city_resale_moneycost import rate_interval
from scripts.analysis.run_city_resale_creditspread_source import parse
from src.analysis.six_month.contracts import add_months


def test_only_the_currency_breakdown_of_total_loans_and_deposits_counts():
    social = "对实体经济发放的人民币贷款余额279.31万亿元,同比增长4.6%;"
    loan = "本外币贷款余额287.25万亿元,同比增长4.6%。月末人民币贷款余额283.33万亿元,同比增长4.7%。"
    deposit = "本外币存款余额358.81万亿元,同比增长7.8%。10月末人民币存款余额350.65万亿元,同比增长7%。"
    assert parse(social + loan + deposit, "2026-10") == [
        ("283.33", "4.7"),
        ("350.65", "7"),
    ]
    assert parse(social + deposit + loan, "2026-10") == parse(loan + deposit, "2026-10")
    for bad in (social, loan * 2, loan.replace("283.33", "300")):
        with pytest.raises(ValueError):
            parse(bad + deposit, "2026-10")
    with pytest.raises(ValueError, match="month"):
        parse(loan + deposit, "2026-09")


def test_growth_and_spread_propagate_different_rounding_intervals():
    def calendar(loan, deposit):
        cal = {}
        for i in range(6):
            m = add_months(date(2021, 1, 1), i)
            row = (loan, deposit) if i >= 3 else ("7.0", "7.0")
            cal[m] = ("2021-07-01", tuple(map(rate_interval, row)))
        return cal

    def vote(a, b):
        return rotation(calendar(a, b), "2021-06", "2021-07-02")

    assert vote("7.2", "7.0") == ("uncertain", 1, 0)
    assert vote("7.3", "7.0") == ("paired", 1, 1)
    assert vote("6.7", "7.0") == ("paired", -1, -1)
    assert vote("7.3", "7.6") == ("mixed", 1, -1)
    assert vote("7.3", "7") == ("uncertain", 1, 0)
    assert rotation(calendar("7.3", "7.0"), "2021-06", "2021-07-01")[0] == "missing"
    assert rotation({}, "2023-05", "2023-07-01")[0] == "break"
    assert rotation({}, "2023-06", "2023-07-01")[0] == "missing"
    assert rotation({}, "2015-01", "2015-02-12")[0] == "break"


def test_easing_needs_both_credit_votes_and_both_rate_votes():
    def votes(rates, x, y):
        return signal({"annual": rates}, ("paired", x, y))["votes"]

    assert votes((1, 1), 1, 1)["B"] == 1
    assert votes((-1, -1), -1, -1)["B"] == -1
    assert votes((-1, 1), 1, 1)["B"] == 0
    assert votes((1, 1), 1, 0)["B"] == 0
    assert votes((1, 1), -1, -1)["B"] == 0
