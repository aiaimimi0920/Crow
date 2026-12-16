from copy import deepcopy
from datetime import date

import pytest

from scripts.analysis.city_market import Release
from scripts.analysis.city_review import diagnostics, flag, join, signals, update
from scripts.analysis.city_rolling import Bulletin
from scripts.analysis.city_season import predict
from scripts.analysis.run_city_review import preview
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

DAY = date(2026, 12, 12)
UPDATE = date(2026, 12, 16)


def _fixture():
    rows = []
    for i in range(-9, 0):
        m = add_months(DAY.replace(day=1), i)
        pub = add_months(m, 1).replace(day=16)
        value = {-4: 101, -3: 100, -2: 100, -1: 99.9}.get(i, 100)
        rows.append(
            Bulletin(Release(m, pub, dict.fromkeys(TRAIN_CITIES, value), False), pub)
        )
    day, new = [predict(rows, DAY, at, "retrieval") for at in (DAY, UPDATE)]
    for w in (day, new):
        for c in w["cities"].values():
            c.update(observed_pct=1.0, observed_sign=1)
    return rows, day, new


def test_identify_exclusive_contribution():
    assert flag("divergent", True) == "existing"
    assert flag("tick_sensitive", False) == "existing"
    assert flag(None, True) == "additional"
    assert flag(None, False) == "none"
    with pytest.raises(ValueError):
        flag("unknown", True)


@pytest.mark.parametrize(
    "old,new,after,expected",
    [
        ("none", "additional", -1, 2),
        ("none", "existing", -1, 2),
        ("additional", "existing", -1, -1),
        ("existing", "none", -1, -1),
        ("none", "none", -1, -1),
        ("none", "additional", 0, 0),
        ("none", "existing", 1, 1),
    ],
)
def test_hold_only_for_a_new_warning_and_strict_reversal(old, new, after, expected):
    a = {"group": old, "baseline_pct": 2}
    b = {"group": new, "baseline_pct": after}
    assert update(a, b) == expected


def test_pair_and_attribute_later_information_to_update_only():
    rows, day, new = _fixture()
    paired = join(rows, day, new, "retrieval")
    c = paired["cities"]["北京"]
    assert c["forecast_sign"] == {"day": 1, "initial": -1, "pivot": -1, "candidate": 1}
    assert c["day_signals"]["group"] == "none"
    assert c["updated_signals"]["group"] == "existing"
    result = diagnostics([paired])
    assert result["initial"]["groups"]["none"]["update_vs_day"]["lost"] == 4
    assert result["revision"]["groups"]["existing"]["wrong"] == 4
    assert not result["initial"]["ready"]["higher"]
    rows[-1].release.indices.update(dict.fromkeys(TRAIN_CITIES, 120))
    assert signals(rows, day, "retrieval")["北京"] == c["day_signals"]


def test_reject_bad_update_and_unknown_outcomes():
    rows, day, new = _fixture()
    with pytest.raises(ValueError, match="unmatched"):
        join(rows, day, day, "retrieval")
    with pytest.raises(ValueError, match="unmatched"):
        join(rows, day, {**new, "issued_on": "2027-01-01"}, "retrieval")
    new["cities"]["武汉"]["observed_pct"] = None
    with pytest.raises(ValueError, match="labels"):
        join(rows, day, new, "retrieval")


def test_legacy_and_conflict_must_reconcile():
    rows, day, _ = _fixture()
    corrupted = deepcopy(day)
    corrupted["cities"]["武汉"]["forecast_pct"]["initial"] = 2
    with pytest.raises(ValueError, match="baseline"):
        signals(rows, corrupted, "retrieval")
    day["cities"]["武汉"]["conflict"] = True
    with pytest.raises(ValueError, match="season"):
        signals(rows, day, "retrieval")


def test_preview_is_unscored_and_has_no_update():
    rows, day, _ = _fixture()
    day.update(clock="retrieval", accuracy=None)
    with pytest.raises(ValueError, match="unscored"):
        preview(rows, day, day)
    for c in day["cities"].values():
        c.update(warning=None, observed_pct=None, observed_sign=None)
    invalid = deepcopy(day)
    invalid["cities"]["北京"]["observed_sign"] = 1
    with pytest.raises(ValueError, match="unscored"):
        preview(rows, invalid, day)
    forecast = preview(rows, day, day)
    assert forecast["accuracy"] is None and forecast["revision"] is None
    day["cities"]["温州"]["warning"] = "tick_sensitive"
    with pytest.raises(ValueError, match="prior warnings"):
        preview(rows, day, day)
