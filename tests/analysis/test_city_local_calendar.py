from datetime import date

import pytest

from scripts.analysis import run_city_local_calendar as study


def test_centered_contrast_and_leave_one_out() -> None:
    ticks = [1000] * 18
    ticks[6] = 1004
    assert study.contrast(ticks) / study.SCALE == 0.2
    ticks[-1] = 1008
    assert study.contrast(ticks) == 0
    values = {str(k): k // 2 for k in range(52)}
    for k, (v, r) in study.exclude(values).items():
        assert r == v - sorted(w for j, w in values.items() if j != k)[25]
    with pytest.raises(ValueError, match="distinct"):
        study.exclude({"a": 1})


def test_history_boundaries(monkeypatch: pytest.MonkeyPatch) -> None:
    anchors = []

    def record(s: date) -> tuple[date, dict]:
        anchors.append(s)
        return date(2018, 1, 5), {"北京": (4, 3)}

    monkeypatch.setattr(study, "premium", record)
    assert not study.calendar(date(2019, 5, 1), date(2019, 5, 12))
    assert study.calendar(date(2019, 6, 1), date(2019, 6, 12)) == {"北京": [(4, 3)] * 5}
    assert anchors == [date(y, 6, 1) for y in range(2017, 2012, -1)]
    with pytest.raises(ValueError, match="unpublished"):
        study.calendar(date(2019, 6, 1), date(2018, 1, 4))


def test_joint_support_and_locked_forecast() -> None:
    x = study.SCALE
    f = dict.fromkeys("UQTDZB", -1.0)
    old = {**f, "X": -1.0}
    good = (2 * x, 2 * x)
    weak = (2 * x, x)
    v = [good] * 3 + [weak] * 2
    w = [good] * 4 + [(0, 0)]
    row = study.decide(f, old, v, w)
    assert row["shifted"] and row["wins"] == 3
    assert row["forecast_pct"]["B"] == -1 and row["forecast_pct"]["M"] == 0.5
    assert study.decide(f, old, w, [])["forecast_pct"]["B"] == 0.5
    assert study.decide(f, old, [], [])["shifted"] is None
    with pytest.raises(ValueError, match="incomplete"):
        study.counts(v[:4], 1)
    f["D"] = old["D"] = 1.0
    assert not study.decide(f, old, w, w)["eligible"]
    up = dict.fromkeys("UQTDZB", 1.0)
    result = study.decide(up, {**up, "X": 1.0, "B": -0.5}, [], [])
    assert all(result["forecast_pct"][k] == -0.5 for k in "BMN")
