import pytest

from scripts.analysis import city_resale_fundlag as model


def test_only_pending_revision_can_use_lag():
    info = {"reference_month": "2021-06", "issued_on": "2021-07-14"}
    rows = {
        f"{y}-0{m}": ("2021-06-15", (m * 20, m * 20), (10, 10))
        for y in (2020, 2021)
        for m in (3, 4, 5)
    }
    assert model.available(rows, info, False)[2] == "not_public"
    assert model.available(rows, info, True)[2] == "added"
    rows["2021-06"] = ("2021-07-14", None, None)
    assert model.available(rows, info, True)[2] == "added"
    rows["2021-06"] = ("2021-07-13", None, None)
    assert model.available(rows, info, True)[2] == "unusable"
    assert (
        model.available(rows, dict(info, reference_month="2022-01"), True)[2]
        == "no_report"
    )


def test_repeated_funds_and_repeated_prices_are_distinct():
    months = list(range(155))
    a = {"months": months, "actions": [["2021-06-12", "k", 1, 1, -1, 1]]}
    b = {
        "months": months,
        "actions": [["2021-05-16", "k", 1, 0, 1, -1], ["2021-06-16", "k", 2, 1, 1, 1]],
    }
    by_price = model.unique_actions(a, b, 0)
    by_fund = model.unique_actions(a, b, 1)
    assert by_price["net"] == 2 and by_price["repeat"]["opposite"] == 1
    assert by_fund["net"] == 0 and by_fund["repeat"]["net"] == 1
    with pytest.raises(ValueError, match="ambiguous"):
        model.unique_actions(a, a, 0)


def test_added_correction_and_initial_veto():
    f = {"A": 1, "N": 2, "D": 1}
    signals = (None, (-1, -1, 1, 1), "added", "2021-05")
    p = model.decide(f, -2, (999, 1000), 1, signals)
    assert p["B"] == p["P"] == -1 and p["C"] == p["R"] == 1
    assert model.decide(f, -2, (999, 1000), -1, signals)["R"] == -1
