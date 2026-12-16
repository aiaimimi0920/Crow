from datetime import date

import pytest

from scripts.analysis.city_resale_relativebid import (
    agreement,
    features,
    predict,
    relative,
    signal,
)


def test_relative_excludes_self_and_treats_touch_as_unknown():
    sample = {k: 1000 + (k >= 13) for k in range(26)}
    assert relative("a", {**sample, "a": 999}) == -1
    assert relative("a", {**sample, "a": 1000}) == 0
    sample[0] = None
    assert relative("a", {**sample, "a": 980}) == 0
    assert relative("a", {**dict.fromkeys(range(51), 1000), "a": 999}) == 0


def test_only_majority_without_using_missing_tier():
    bands = dict.fromkeys(range(52), (999, 999, 999))
    bands[0] = [997, 997, None]
    flags = features(0, bands, dict.fromkeys(bands, 999))
    assert flags == {"S": -1, "G": 0, "A": -1, "D": 0, "P": -1}
    bands[0] = [998, 998, 995]
    assert features(0, bands, dict.fromkeys(bands, 999))["S"] == 0


def test_veto_preserves_credit_and_other_origins():
    flags = dict.fromkeys("SGADP", -1)
    assert predict(-2, 1, -2, True, flags)["S"] == 1
    assert predict(-2, 1, -2, True, flags)["B"] == -2
    assert predict(-2, 1, 1, False, flags)["R"] == -2
    assert predict(1, 1, 1, False, flags)["S"] == 1
    flags["S"] = 0
    assert predict(-2, 1, 1, False, flags)["S"] == 1
    assert predict(-2, 1, 1, False, flags)["H"] == -2


def test_reject_price_at_wrong_issue():
    w = {
        "origin": "2024-06-12",
        "reference_month": "2024-05",
        "issued_on": "2024-06-17",
    }
    cal = {date(2024, 5, 1): {"public_by_day": "2024-06-18"}}
    with pytest.raises(ValueError, match="price clock"):
        signal(w, "revision", "北京", cal, {})


def test_missing_signs_stay_in_denominator():
    rows = [{"firm": -1, "flags": dict.fromkeys("SGADP", v)} for v in [1, -1, 0, 0]]
    assert agreement(rows)["S"] == {"same": 1, "opposite": 1, "none": 2}
