from datetime import date

import pytest

from scripts.analysis.run_city_saving_release import decide, impulses, repair


def test_repair_can_still_be_negative_and_must_be_strict() -> None:
    assert repair([993, 990, 998, 997, 993, 999])
    assert not repair([999, 990, 998, 997, 993, 999])
    assert not repair([993, 990, 998, 1001, 993, 1002])
    with pytest.raises(ValueError, match="complete"):
        repair([996] * 5)


def test_same_day_is_excluded_and_missing_is_not_support() -> None:
    early: dict = {date(2020, 1, 1): (date(2020, 2, 12), {})}
    late: dict = {date(2020, 2, 1): (date(2020, 3, 12), {})}
    a = impulses(early | late, early | late, "2020-03-12", "2020-01")
    assert a["end"] == "2020-01" and not a["ahead"] and not a["loan"]
    assert impulses(early | late, early | late, "2020-03-13", "2020-01")["ahead"]
    with pytest.raises(ValueError, match="clocks"):
        impulses(early | late, early, "2020-03-13", "2020-01")


def test_only_confirmed_repairs_are_eligible() -> None:
    f = dict.fromkeys("UQTDZB", -1.0)
    old = {**f, "X": -1.0}
    ticks = [990] * 5 + [996]
    flow = {"saving": -1, "loan": 1}
    for s in (-1, 0, 1):
        for l in (-1, 0, 1):
            c = decide(f, old, ticks, {"saving": s, "loan": l})["forecast_pct"]
            assert c["M"] == 0.5 and c["N"] == -1
            assert c["B"] == (0.5 if s < 0 < l else -1)
    assert not decide(f, old, [], flow)["local"]
    f["D"] = old["D"] = 1.0
    assert not decide(f, old, ticks, flow)["local"]
    with pytest.raises(ValueError, match="partition"):
        decide(f, {**old, "X": 1}, ticks, flow)
