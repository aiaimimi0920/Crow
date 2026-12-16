import json
import os
from datetime import date
from pathlib import Path

import pytest

from scripts.analysis.city_resale_gtv import quarter, schedule, snapshot, sources
from scripts.analysis.city_resale_gtv_source import ROOT, SHEET, extract


def test_separate_clocks_and_bases():
    data, _ = sources({"sources": {}})
    jobs = schedule(data, 0)
    assert ("2024-08-31", "2024Q2", "P", "北京", 1) in jobs
    assert ("2025-08-26", "2025Q2", "C", None, 0) in jobs
    assert ("2025-08-26", "2025Q2", "D", None, 1) in jobs
    assert ("2025-08-27", "2025Q2", "P", "北京", 0) in jobs
    assert ("2025-05-07", "2025Q1", "B", "北京", 1) in schedule(data, 7)
    assert ("2026-03-16", "2025Q4", "D", None, -1) in jobs
    assert data["quarters"]["2025Q4"]["values"]["existing"] == [4820, -353]
    assert data["local"]["2024Q1"]["agency_tenths_yoy"] is None


def test_registration_clock_and_ranges():
    book = {
        "2023-02-12": {"units": [[10, 12], None]},
        "2023-03-12": {"units": [[20, 20], [8, 11]]},
        "2023-04-12": {"units": [None, [20, 20]]},
        "2023-05-12": {"units": [None, [30, 31]]},
    }
    m = date(2023, 3, 1)
    assert quarter(snapshot(book, "2023-04-30"), m) is None
    assert quarter(snapshot(book, "2023-05-12"), m) == [58, 63]


@pytest.mark.skipif(
    not os.getenv("CROW_GTV_CACHE"), reason="requires original exchange files"
)
def test_exchange_sources():
    data = extract(
        Path(os.environ["CROW_GTV_CACHE"]), Path(os.environ["CROW_BROKER_CACHE"])
    )
    assert data == json.loads((ROOT / SHEET).read_bytes())
