from datetime import date

import pytest

from scripts.analysis.city_beijing_credit import local
from scripts.analysis.city_beijing_credit_source import HOST, LEGACY
from scripts.analysis.run_city_credit_vintage import delay, filename_day


def row(stamp: str) -> dict:
    return {
        "observation_month": "2021-01",
        "attachment_url": HOST + "/beijing/132014/100/" + stamp + ".xls",
        "input_available_at": "2026-12-13T08:47:11+08:00",
    }


def test_filename_can_only_delay_never_advance_or_override_actual():
    a, b = date(2021, 1, 1), date(2021, 2, 1)
    loans = {
        a: (date(2021, 3, 1), row("2022041315165325672")),
        b: (date(2021, 3, 29), row("2021032509000012345")),
    }
    new, changes = delay(loans)
    assert new[a][0] == date(2022, 4, 13) and new[b] == loans[b]
    assert len(changes) == 1 and loans[a][0] == date(2021, 3, 1)
    assert new[a][1]["input_available_at"] == loans[a][1]["input_available_at"]
    assert local({a: new[a]}, date(2022, 4, 13))["state"] == "unavailable"


@pytest.mark.parametrize(
    "stamp", ["2026023001020312345", "2027010101020312345", "unknown"]
)
def test_changed_filename_requires_review(stamp):
    with pytest.raises(ValueError):
        filename_day(row(stamp))


def test_legacy_is_not_a_timestamp():
    assert (
        filename_day(
            {
                "attachment_url": HOST + LEGACY + "2015.xls",
                "observation_month": "2015-03",
            }
        )
        is None
    )
