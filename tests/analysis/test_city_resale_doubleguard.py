import pytest

from scripts.analysis.city_resale_doubleguard import decide, distinct, index
from scripts.analysis.city_resale_handoff import clocks

F = {"A": 1, "D": -1, "N": 1}
RISK = {"B": 0.625, "H": 0.375, "P": 0.625, "C": 0.5}


def test_one_price_month_must_survive_old_common_component():
    prior = {"B": 0.625, "H": 0.25}
    f, tag = decide(F, (999, 999), 1, RISK, prior, True)
    assert tag == "common" and f["H"] == f["Y"] == f["R"] == -0.5
    assert f["B"] == f["C"] == 1
    f, tag = decide(F, (999, 999), 1, RISK, prior, False)
    assert tag == "kept" and f["B"] == f["T"] == -0.5
    assert decide(F, (999, 999), 1, RISK, None, True)[0]["B"] == 1


def test_changed_or_flat_previous_direction_not_reversed_again():
    for old in (0, -1):
        for initial in (False, True):
            f, tag = decide(F, (1000, 1000), old, RISK, RISK, initial)
            assert f["B"] == f["H"] == 1 and f["R"] == -0.5 and tag == "changed"
    assert decide(F, (999, 999), 1, None, RISK, True)[1] is None


def test_first_score_need_not_be_first_action():
    rows = [
        ["2022-01-19", "city", "2021-12", "e", "R", 1, -1, "changed"],
        ["2022-02-12", "city", "2021-12", "l", "BR", -1, 3, "kept"],
    ]
    assert distinct(rows, "B", False)["net"] == 0
    assert distinct(rows, "B", True)["net"] == -1
    assert distinct(rows, "R", True)["net"] == 1
    with pytest.raises(ValueError, match="ambiguous"):
        distinct(rows * 2, "R", False)


def test_same_day_prior_and_future_score_rejected():
    w = {
        "origin": "2022-02-12",
        "issued_on": "2022-02-13",
        "reference_month": "2021-12",
    }
    with pytest.raises(ValueError, match="handoff"):
        clocks(
            {"initial": [w], "revision": [dict(w, reference_month="2022-01")]},
            "revision",
        )
    record = [w["origin"], "city", w["reference_month"], "2022-02-14", 0, RISK]
    with pytest.raises(ValueError, match="issuance"):
        index([record], [w])
