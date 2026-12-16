from datetime import date

import pytest

from scripts.analysis.city_beijing_season import citations, decide, evidence
from scripts.analysis.city_beijing_volume import FIELDS, Report
from src.analysis.six_month.contracts import add_months


def panel(at, amounts):
    return {
        add_months(at.replace(day=1), i): [
            Report(date(2024, 5, 1), v, "signed", "url") for v in values
        ]
        for i, values in zip((-15, -14, -13, -3, -2, -1), amounts, strict=True)
    }


def test_timely_intervals_no_midpoint_or_backfill():
    at = date(2024, 6, 12)
    cal = panel(at, [[100], [100], [100], [120], [110], [80]])
    assert evidence(cal, at)["vote"] == 1
    cal[date(2024, 5, 1)].append(Report(at, 70, "signed", "other"))
    assert evidence(cal, at)["vote"] == 1
    assert evidence(cal, date(2024, 6, 13))["status"] == "overlap"
    cal.pop(date(2023, 5, 1))
    assert evidence(cal, at)["status"] == "missing"


def test_majority_required_and_spring_pairing():
    for m, status in [
        (2, "split_holiday"),
        (3, "mixed"),
        (4, "mixed"),
        (5, "split_holiday"),
        (6, "mixed"),
    ]:
        at = date(2025, m, 12)
        cal = panel(at, [[100], [100], [100], [80], [80], [200]])
        info = evidence(cal, at)
        assert info["status"] == status and info["vote"] == 0


def test_only_opposition_and_constant_coverage():
    info = {"vote": 1, "total": 1, "level": 0}
    out = decide(dict.fromkeys("UFAQ", -2), info, 1)["forecast_pct"]
    assert out["B"] == out["S"] == out["M"] == out["T"] == 1 and out["N"] == -2
    assert decide(dict.fromkeys("UFAQ", -2), info, 0)["forecast_pct"]["B"] == -2
    assert not any(decide(dict.fromkeys("UFAQ", 0), info, 1)["forecast_sign"].values())
    assert decide(dict.fromkeys("UFAQ", -2), {}, 1)["forecast_pct"]["S"] == -2


def test_supplement_modes_and_real_clock():
    header = (",".join(FIELDS) + "\n").encode()
    a = header + b"2021-06,2021-08-04,18849,signed,https://example.org/a\n"
    b = a + b"2021-06,2021-07-06,18849,traded,https://example.org/b\n"
    assert not citations(header, b, "original", "publication_proxy")
    at = date(2021, 7, 12)
    assert not evidence(citations(header, b, "signed", "publication_proxy"), at)[
        "ranges"
    ]
    assert (
        evidence(citations(header, b, "traded", "publication_proxy"), at)["level"] == 1
    )
    assert not evidence(citations(header, b, "stress", "retrieval"), at)["ranges"]
    with pytest.raises(ValueError, match="invalid supplement"):
        citations(header, a.replace(b"08-04", b"06-30"), "signed", "publication_proxy")
