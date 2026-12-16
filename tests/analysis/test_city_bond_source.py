from datetime import date, timedelta
from io import BytesIO

import pytest
from openpyxl import Workbook

from scripts.analysis.city_bond_source import (
    FIELDS,
    HEADERS,
    periods,
    spreadsheet,
    verify,
)


def test_query_periods_respect_limit_and_start_after_first_release():
    last = date(2014, 11, 2)
    for a, b in periods():
        assert date.fromisoformat(a) == last + timedelta(days=1)
        last = date.fromisoformat(b)
        assert 0 <= (last - date.fromisoformat(a)).days < 365
    assert last == date(2026, 4, 30)


def test_compare_every_tenor_and_keep_working_weekends():
    day = "2023-01-28"
    row = (day, *(f"2.0{i}" for i in range(9)))
    entry = {
        "workTime": day,
        "qxmc": "中债国债收益率曲线",
        **dict(zip(FIELDS, row[1:], strict=True)),
    }
    book = Workbook()
    book.active.append(HEADERS)
    book.active.append(row)
    file = BytesIO()
    book.save(file)
    sheet = spreadsheet(file.getvalue())
    assert verify(day, day, [entry], sheet) == {day: list(range(200, 209))}
    with pytest.raises(ValueError, match="copies"):
        verify(day, day, [{**entry, "twoYear": "2.55"}], sheet)
    with pytest.raises(ValueError, match="duplicate"):
        verify(day, day, [entry, entry], [*sheet, row])
    with pytest.raises(ValueError, match="identity"):
        verify(day, day, [{**entry, "qxmc": "地方债"}], sheet)
    with pytest.raises(ValueError, match="precision"):
        verify(
            day,
            day,
            [{**entry, "threeMonth": "2.001"}],
            [HEADERS, (day, "2.001", *row[2:])],
        )
