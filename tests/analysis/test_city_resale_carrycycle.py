import pytest

from scripts.analysis.city_resale_carrycycle import lead, reports


def row(month, day, level):
    return {
        "observation_month": month,
        "public_by_day": day,
        "residential_yoy_tenths": level,
        "deposit_yoy_tenths": level,
        "mortgage_yoy_tenths": level,
        "residential_supply": {"starts": [1, level], "completed": [1, -level]},
    }


def test_strict_day_and_same_calendar_month():
    rows = [
        row("2020-03", "2020-04-17", 20),
        row("2021-02", "2021-03-16", 12),
        row("2021-03", "2021-04-16", -30),
    ]
    clock = {"origin": "2021-04-12", "issued_on": "2021-04-16"}
    assert reports(rows, clock) is None
    assert reports(rows, {**clock, "issued_on": "2021-04-17"}) == (rows[0], rows[2])


@pytest.mark.parametrize(
    "old,new,arms",
    [(100, -10, "ABCR"), (10, 10, "ABCRYP"), (0, 1, "AY"), (-200, 200, "AY")],
)
def test_separate_compounding_from_current_growth(old, new, arms):
    pair = (row("", "", old), row("", "", new))
    assert lead(pair, 1) == set(arms)
    assert ("B" in lead(pair, -1)) == (old == -200)


def test_missing_credit_is_not_a_zero_rate():
    a = row("", "", 100)
    assert lead((a, {**a, "mortgage_yoy_tenths": None}), 1) == {"A"}
    assert lead(None, 1) == {"A"}
