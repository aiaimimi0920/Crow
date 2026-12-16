import pytest

from scripts.analysis.city_resale_cashmix import flags, replay, window
from scripts.analysis.run_city_resale_cashmix_source import (
    LABELS,
    capital,
    coast,
    validate,
)


def series():
    return {
        f"2024-{i:02}": {
            "public_by_day": f"2024-{i + 1:02}-18",
            "balances": [1000, 400, 600, 1000, 300 + i * 10, 700 - i * 10],
        }
        for i in range(1, 8)
    }


def test_visible_does_not_substitute_or_backfill():
    d = series()

    def choose(day):
        return window("北京", d, "2024-08-12", day)[:2]

    assert choose("2024-08-18") == ("2024-06", "available")
    assert choose("2024-08-19") == ("2024-07", "available")
    d["2024-04"]["public_by_day"] = None
    assert choose("2024-08-19") == ("2024-07", "history")
    d["2024-04"]["public_by_day"] = "2024-08-19"
    assert choose("2024-08-19") == ("2024-07", "history")
    d["2024-07"]["public_by_day"] = "2024-09-10"
    d["2024-06"]["public_by_day"] = "2024-09-10"
    assert choose("2024-08-19") == (None, "stale")


@pytest.mark.parametrize("m", ["2023-01", "2025-01", "2026-03"])
def test_breaks(m):
    t = m[:5] + f"{int(m[-2:]) + 2:02}-12"
    assert window("北京", {m: {"public_by_day": m + "-30"}}, t, t) == (m, "break", [])


def test_persistence_rounding_and_placebo():
    values = [r["balances"] for r in series().values()][1:]
    assert flags(values) == "SEDL"
    assert flags(values[::-1]) == "P"
    values[-2][4] = values[1][4] + 1
    assert flags(values) == "L"
    assert flags([v[:3] * 2 for v in values]) == ""
    assert (
        flags([v[3:] * 2 for v in [r["balances"] for r in series().values()][1:]])
        == "EH"
    )


@pytest.mark.parametrize("k", [-2, 0, 2])
def test_down_only_and_city_scope(k):
    cell = {"forecast_pct": {"K": k, "U": k, "N": k}, "forecast_sign": {"K": k // 2}}
    w = {
        "origin": "2024-08-12",
        "issued_on": "2024-08-12",
        "cities": {"北京": cell, "武汉": cell},
    }
    cs = replay([w], {"北京": series()})[0]["cities"]
    assert cs["北京"]["forecast_pct"]["S"] == (1 if k < 0 else k)
    assert cs["武汉"]["forecast_pct"]["S"] == k
    assert all(c["forecast_pct"]["K"] == k for c in cs.values())


def test_split_and_pdf_calendar():
    vs = [100, 40, 59, 80, 30, 50]
    lines = (
        ["（一）境内存款 190 210"]
        + [f"{s} 12 {v}" for s, v in zip(LABELS, vs, strict=True)]
        + ["3.财政性存款"]
    )
    text = "\n".join(lines)
    assert coast(text, "2022-02") == vs
    with pytest.raises(ValueError):
        coast(text, "2022-03")
    with pytest.raises(ValueError):
        coast(text + text, "2022-02")
    with pytest.raises(ValueError):
        validate(vs[:-1] + [52])


def test_beijing_current_column_not_old_or_future():
    vs = [100, 40, 60, 108000, 30000, 78000]
    rows = (
        [[""]] * 5
        + [["（一）境内存款", 10, 200000, ""]]
        + [[s, 10, v, ""] for s, v in zip(LABELS, vs, strict=True)]
    )
    assert capital(rows, "2026-02") == [v * 100 for v in vs]
    rows[-1][-1] = 100
    with pytest.raises(ValueError):
        capital(rows, "2026-02")
    rows[-1][-1] = ""
    rows[-1][2] -= 0.001
    with pytest.raises(ValueError):
        capital(rows, "2026-02")
