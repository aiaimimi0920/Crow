import pytest

from scripts.analysis.city_resale_originclock import early, late, signal

EARLY = dict.fromkeys("NUXZBLJA", -1)
LATE = dict(EARLY, **dict.fromkeys("UXZBLJA", 1))
VOTES = [1, 1, 1, 0]


def test_same_day_is_not_earlier():
    def report(month, day, value):
        return {
            "observation_month": month,
            "public_by_day": day,
            "residential_yoy_tenths": value,
            "deposit_yoy_tenths": value,
            "mortgage_yoy_tenths": value,
            "residential_supply": {"starts": [20, 2]},
        }

    rows = [report("2019-08", "2019-09-16", 1), report("2019-09", "2019-10-18", 3)]
    w = {
        "origin": "2019-10-12",
        "reference_month": "2019-09",
        "issued_on": "2019-10-18",
    }
    assert signal(rows, w) == (None, None)
    assert signal(rows, dict(w, issued_on="2019-10-19")) == (VOTES, "2019-10-18")
    assert late(1, LATE, EARLY, VOTES, None, "2019-10-18", "2019-10-18") == {
        "actions": "BC",
        "timing": "same",
    }


def test_revision_does_not_require_future_forecasts():
    assert early(1, EARLY, VOTES, 999)["actions"] == "BD"
    assert early(1, EARLY, VOTES, 1000)["actions"] == "BC"
    assert early(1, EARLY, None, 1002) is None
    assert early(1, dict(EARLY, A=1), VOTES, 1002) is None
    assert (
        late(1, LATE, EARLY, VOTES, VOTES, "2019-10-17", "2019-10-18")["actions"]
        == "PBD"
    )
    with pytest.raises(ValueError):
        late(1, LATE, EARLY, VOTES, None, "2019-10-17", "2019-10-18")
