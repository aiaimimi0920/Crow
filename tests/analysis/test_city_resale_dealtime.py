"""Check strict versus lead/lag controls and primary copies when available."""

import os
from pathlib import Path

import pytest

from scripts.analysis.city_resale_dealtime import book, votes


def test_clocks():
    entries, _ = book()
    assert entries["2018-05-12"] == [0, 0, -1, 0]
    assert "2018-04-12" not in entries
    assert entries["2017-12-12"] == [0, 0, -1, -1]
    assert entries["2020-09-12"] == [1, 1, 1, 1]


def test_no_cross_story_pair_or_conflict():
    rows = [
        {"month": "2018-03", "comparison": "monthly", "buyer": a, "seller": b}
        for a, b in [("0", "1"), ("1", "0")]
    ]
    assert votes(rows, "2018-04-12") == [0, 1, 1, 1]
    rows.append(dict(rows[0], buyer="-1", seller="-1"))
    assert votes(rows, "2018-04-12") == [0, 0, 0, 0]


@pytest.mark.skipif(
    not os.getenv("CROW_DEALTIME_CACHE"), reason="needs original articles"
)
def test_sources():
    assert len(book(Path(os.environ["CROW_DEALTIME_CACHE"]))[0]) == 10
