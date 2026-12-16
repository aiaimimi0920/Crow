import pytest

from scripts.analysis.city_resale_streaklease import expiry, merge, prior_reason


def test_immediate_expiry_only():
    old = {"L": 1, "A": -1}
    assert expiry(old, {"L": 1, "A": 1})
    assert not expiry(old, {"L": -1, "A": 1})
    assert not expiry(old, {"L": 1, "A": -1})
    assert not expiry({"L": 1, "A": 1}, {"L": -1, "A": -1})
    assert not expiry({"L": 0, "A": 0}, {"L": 1, "A": 1})


def test_each_addition_counted_once():
    assert merge(True, True, True, True) == "PBCD"
    assert merge(False, True, True, True) == "PCD"
    assert merge(False, True, True, False) == "PD"
    assert merge(False, False, True, True) == "CD"
    assert merge(False, True, False, True) == ""


def test_annual_requires_identical_action():
    old = {"forecast_pct": {"J": 2, "A": -1}}
    source = {"flags": "PACD", "forecast_pct": {"J": 2, "P": -1}}
    assert prior_reason(old, source) == "annual"
    assert prior_reason(old, dict(source, flags="PB")) == "concentrated"
    source["forecast_pct"]["P"] = -2
    with pytest.raises(ValueError, match="inconsistent"):
        prior_reason(old, source)
