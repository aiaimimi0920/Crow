from datetime import datetime

import pytest

from scripts.analysis import city_resale_ridership as model
from scripts.analysis import run_city_resale_ridership_source as source


def test_late_upload_is_not_usable_from_original_date():
    date = source.release_day(
        datetime.fromisoformat("2024-03-29T14:39:00+08:00"),
        source.SITE + "202403/t20240329_4095093.html",
        "./P020240411342981877661.pdf",
    )
    assert str(date) == "2024-04-11"
    with pytest.raises(ValueError, match="URL"):
        source.release_day(
            datetime.fromisoformat("2024-03-29T14:39:00+08:00"),
            source.SITE + "202403/t20240329_4095093.html",
            "../P020240411342981877661.pdf",
        )
    assert source.tenths(-1.25) == -13
    with pytest.raises(ValueError, match="table"):
        source.pdf_rates("旧口径")


def test_no_backfill_or_fallback_from_combined_january_and_february():
    a = {"rates": {}, "public_by_day": "2024-04-11"}
    b = {"rates": {}, "public_by_day": "2024-04-29"}
    records = {"2024-02": a, "2024-03": b}
    assert model.available(records, "2024-04-12", "2024-04-29") is None
    assert model.available(records, "2024-05-12", "2024-05-12")[0] == "2024-03"
    assert model.available(records, "2024-06-12", "2024-06-12") is None
    a["public_by_day"] = "2024-05-12"
    assert model.available(records, "2024-05-12", "2024-05-12") is None


def test_local_and_relative_bounds_are_strict_and_distinct():
    old = {"北京": [0, 0, 0], "广东": [0, 0, 0], "总计": [0, 0, 0]}
    new = {"北京": [2, 4, 4], "广东": [4, 4, 4], "总计": [0, 0, 0]}
    flags, score = model.signal("北京", old, new)
    assert flags["A"] and not flags["B"] and flags["H"] and score == 4
    flags, _ = model.signal("广东", old, new)
    assert flags["B"] and not flags["R"]
    new["总计"] = [-3, 0, 0]
    new["北京"][0] = 1
    flags, _ = model.signal("北京", old, new)
    assert flags["C"] and not flags["B"]


def test_one_province_is_one_vote_and_tied_places_are_shared():
    def row(q, y):
        return {
            "mobility": ("2025-03", q, 1),
            "observed_sign": y,
            "observed_pct": y,
            "forecast_sign": dict.fromkeys(model.ARMS, 1) | {"D": -1},
            "forecast_pct": dict.fromkeys(model.ARMS, 1) | {"D": -1},
        }

    rows = [
        {
            "origin": "2025-05-12",
            "cities": {
                "深圳": row("广东", 1),
                "广州": row("广东", 1),
                "惠州": row("广东", -1),
                "北京": row("北京", -1),
            },
        }
    ]
    data = model.review(rows, "all")
    assert data["areas"] == 2 and data["area_mean"] == pytest.approx(-1 / 3)
    assert data["capture"]["passengers"] == "1/2" and data["without_best"] == -1
    assert model.review(rows, "province")["areas"] == 1
