from datetime import date

import pytest

from scripts.analysis.city_resale_fundmatch import (
    funding,
    hindsight,
    leave_year,
    match,
)
from scripts.analysis.run_city_resale_fundmatch import audit


def test_no_same_day_stale_or_backfill_after_missing_field():
    w = {"origin": "2022-04-12", "issued_on": "2022-04-12"}
    r = {
        "observation_month": "2022-02",
        "public_by_day": "2022-03-15",
        "mortgage_yoy_tenths": 1,
        "deposit_yoy_tenths": -1,
    }
    newer = {
        **r,
        "observation_month": "2022-03",
        "public_by_day": "2022-04-12",
        "deposit_yoy_tenths": 0,
    }
    assert funding([r, newer], w)["pair"] == "+-"
    assert funding([r, newer], {**w, "issued_on": "2022-04-13"})["pair"] is None
    assert (
        funding([r], {**w, "origin": "2022-05-12", "issued_on": "2022-05-12"})["month"]
        is None
    )
    with pytest.raises(ValueError, match="invalid funding month"):
        funding([{**r, "public_by_day": "2022-02-27"}], w)


def test_pair_filters_both_sides_and_preserves_half_vote():
    ds = [date(2015 + i, 1, 1) for i in range(5)]
    signs = dict(zip(ds, ["+-", "++", "--", "-+", None], strict=True))
    sample = [(m, 2, int(m.year == 2015)) for m in ds]
    q, keep = match(sample, signs, "+-", 2)
    assert keep == sample[:1]
    assert q["mass"] == {"A": 10, "D": 8, "P": 2, "B": 4, "C": 4}
    assert q["rates"]["P"] == 0.5
    assert q["from_2015"]["A"] == 1 / 11
    assert match(sample, signs, "+-", 3)[0]["rates"].keys() == set("ABCD")
    assert match(sample, signs, None, 3)[0]["rates"].keys() == {"A"}
    with pytest.raises(ValueError, match="base"):
        match(sample, signs, "+-", 11)


def test_support_uses_months_not_number_of_rows():
    sample = [
        (date(2015, 12, 1), 2, 0),
        (date(2016, 10, 1), 4, 0),
        (date(2016, 12, 1), 1, 0),
    ]
    assert leave_year(sample) == 1


def test_hindsight_cannot_split_ties_or_turn_flat_into_a_loss():
    z = hindsight([(0.5, 1), (0.5, -1), (0, 0), (-0.5, -1)])
    assert z["prefix"] == z["batch"] == z["exact_net"] == 0
    assert hindsight([(0, 1), (0, 1)])["exact_saved"] == 2
    assert hindsight([(0, -1)])["exact_actions"] == 0
    assert hindsight([(0, 1), (0, -1)])["exact_actions"] == 0
    assert hindsight([(0.5, 1), (-0.5, -1)])["prefix"] == 1


def test_unsupported_is_not_in_shared_score_and_subgroups_do_not_rerank():
    c = {
        "forecast_sign": {"J": -1},
        "fund_p": {"A": 0.7, "D": 0.6},
        "fund_rank": 0,
        "flags": "AD",
        "observed_sign": 1,
    }
    w = {"matched": {"joint": {}}, "fund_pair": {"pair": "--"}, "cities": {"x": c}}
    stats = audit([w], ["x"], "primary")
    assert stats["counts"]["mismatch_rises"] == 1
    assert stats["shared"]["A"]["brier"] is None
    assert stats["hindsight_only"] is None
    assert audit([w], ["x"], "joint")["hindsight_only"]["exact_net"] == 1
