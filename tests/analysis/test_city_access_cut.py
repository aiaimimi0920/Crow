import csv
from datetime import date

import pytest

from scripts.analysis.run_city_access_cut import CAT, decide, first_origin, schedule


def test_next_day_and_commencement_both_matter():
    d = date.fromisoformat
    assert first_origin(d("2025-12-11"), d("2025-12-12")) == d("2025-12-12")
    assert first_origin(d("2025-12-12"), d("2025-12-12")) == d("2026-01-12")
    assert first_origin(d("2025-12-11"), d("2025-12-13")) == d("2026-01-12")


def test_fixed_city_scope_and_calendar():
    rows = list(csv.DictReader(CAT.read_text(encoding="utf-8").splitlines()))
    events = schedule(rows)
    assert len(events) == 36
    assert events["2024-10-12", "深圳"]["months_cut"] == 24
    assert events["2024-10-12", "广州"]["months_cut"] == 6
    assert events["2024-08-12", "广州"]["step"] == 3
    assert events["2025-08-12", "北京"]["kind"] == "other"
    assert ("2025-12-12", "北京") not in events
    assert events["2026-03-12", "北京"]["step"] == 3
    assert ("2026-04-12", "北京") not in events
    for patch in (
        {"months": "72"},
        {"url": "https://www.beijing.gov.cn.example.com/"},
        {"kind": "cut"},
        {"confirmation": "https://www.beijing.gov.cn/"},
        {"zone": "五环外"},
    ):
        with pytest.raises(ValueError):
            schedule([rows[0], {**rows[1], **patch}])


def test_no_double_flip_or_overriding_intermediate_disagreement():
    f = dict.fromkeys("UQTDZB", -2)
    old = {**f, "X": -2}
    assert decide(f, old, {"kind": "cut"})["forecast_pct"]["B"] == 1
    assert decide(f, old, {"kind": "other"})["forecast_pct"]["B"] == -2
    assert decide(f, old, {"kind": "other"})["forecast_pct"]["M"] == 1
    assert (
        decide({**f, "D": 1}, {**old, "D": 1}, {"kind": "cut"})["forecast_pct"]["B"]
        == -2
    )
    up = dict.fromkeys("UQTDZB", 2)
    assert (
        decide(up, {**up, "X": 2, "B": -1}, {"kind": "cut"})["forecast_pct"]["B"] == -1
    )
