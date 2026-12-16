from datetime import date, timedelta
from fractions import Fraction

from scripts.analysis.city_resale_bankrotation import (
    CODES,
    eligible,
    observe,
    periods,
    rotation,
)


def test_broad_stall_boundary():
    def check(h, n, k):
        return eligible(h, [{}, {"cities": 4, "positive": n, "raw": [k, 2]}])

    assert check(1, 3, 4)
    assert not check(1, 2, 4)
    assert not check(1, 3, 3)
    assert not check(-1, 4, 8)
    assert not eligible(1, None)


def test_no_tie_break_and_no_absolute_decline_on_flat():
    assert rotation({"B": 3, "M": 2, "R": 1}) == ("B>M>R", "PABD")
    assert rotation({"B": 2, "M": 1, "R": Fraction(3, 4)}) == ("B>M>R", "PABCD")
    assert rotation({"B": 2, "M": 2, "R": 1}) == ("B=M>R", "ABD")
    assert rotation(dict.fromkeys("BMR", 1)) == ("B=M=R", "D")


def test_issued_day_and_later_closes_are_not_read():
    days = [date(2020, 1, 1) + timedelta(days=i) for i in range(66)]
    data = {code: {d: (100, 2, 3) for d in days[:64]} for code in CODES.values()}
    data[CODES["B"]][days[63]] = (101, 2, 3)
    data[CODES["R"]][days[63]] = (99, 2, 3)
    assert observe(days, data, str(days[64]))["flags"] == "PABCD"
    assert observe(days, data, str(days[63])) == {"skip": "history"}


def test_price_year_and_target_year_are_different():
    assert list(periods({"origin": "2020-07-12", "reference_month": "2020-05"})) == [
        "all",
        "other_prices",
    ]
    assert list(periods({"origin": "2021-12-12", "reference_month": "2021-10"})) == [
        "all",
        "other_targets",
    ]
