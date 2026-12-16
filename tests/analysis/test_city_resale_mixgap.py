import pytest

from scripts.analysis.city_resale_mixgap import decide, latest


def record(price=2, deposit=-2, loan=-2):
    return {
        "home_value_yoy_tenths": price,
        "residential_yoy_tenths": 0,
        "sales_value_yoy_tenths": 0,
        "mortgage_yoy_tenths": loan,
        "deposit_yoy_tenths": deposit,
    }


@pytest.mark.parametrize(
    "r,expected",
    [
        (record(), "ABCYPHR"),
        (record(price=1), "AY"),
        (record(loan=-1), "AC"),
        (record(deposit=None), "AC"),
        (None, "A"),
    ],
)
def test_require_both_gaps_strictly_outside_rounding(r, expected):
    flags = decide(dict.fromkeys("BFG", -1), r)
    assert {k for k, v in flags.items() if v} == set(expected)


def test_no_market_confirmation():
    flags = decide({"B": 1, "F": -1, "G": 1}, record())
    assert {k for k, v in flags.items() if v} == {"P", "H"}


def test_skip_same_day_but_never_fill_missing_from_older_report():
    rows = [
        dict(record(), observation_month="2023-02", public_by_day="2023-03-15"),
        dict(
            record(loan=None), observation_month="2023-03", public_by_day="2023-04-18"
        ),
    ]
    assert latest(rows, "2023-04-12", "2023-04-18") == rows[0]
    r = latest(rows, "2023-04-12", "2023-04-19")
    assert r == rows[1] and not decide(dict.fromkeys("BFG", -1), r)["B"]
    assert latest(rows, "2023-06-12", "2023-06-12") is None
