import csv
from datetime import date
from hashlib import sha256

import numpy as np
import pytest

from scripts.analysis.city_resale_retailturn import passes, signal, study, timeline
from scripts.analysis.city_retail_source import PERIODS, table_values
from scripts.analysis.run_city_resale_retailturn import SOURCE, SOURCE_SHA
from src.analysis.six_month.__main__ import ROOT


def test_month_not_ytd():
    labels = [
        "社会消费品零售总额",
        "其中：限额以上单位商品零售",
        "家具类",
        "建筑及装潢材料类",
        "家用电器和音像器材类",
    ]
    cols = ["绝对量（亿元）", "同比增长（%）"]
    rows = [
        ["指标", "3月", "1—3月"],
        cols * 2,
        *[[a, "123", "-2.4", "999", "8.5"] for a in labels],
    ]
    assert table_values(rows, 3) == dict.fromkeys("TGFDA", -24)
    with pytest.raises(ValueError):
        table_values(rows + [rows[3]], 3)
    with pytest.raises(ValueError):
        table_values(rows, 2)
    rows[0] = ["指标", "1—3月", "3月"]
    with pytest.raises(ValueError):
        table_values(rows, 3)


def data():
    raw = (ROOT / SOURCE).read_bytes()
    assert sha256(raw).hexdigest() == SOURCE_SHA
    rows = list(csv.DictReader(raw.decode().splitlines()))
    assert [r["period"] for r in rows] == [str(t)[:7] for t in PERIODS]
    return rows


def test_real_clocks():
    rows = data()
    assert len(rows) == 54 and rows[1]["period"] == "2022-02"
    assert signal(rows, date(2023, 2, 3), "archive") is None
    assert signal(rows, date(2023, 2, 4), "archive")["last"] == "2022-12"
    assert signal(rows, date(2022, 12, 12), "published")["last"] == "2022-10"
    assert signal(rows, date(2026, 4, 12), "retrieval") is None
    assert signal(rows, date(2026, 4, 12), "archive")["last"] == "2026-02"


def test_strict_relative_gains_and_lag():
    rows = data()[:6]
    for i, r in enumerate(rows):
        r.update(T=i, G=i, F=i * 2, D=i, A=0)
    day = date(2023, 2, 12)
    assert signal(rows, day, "archive")["flags"] == "FT"
    rows[-1]["D"] += 1
    assert signal(rows, day, "archive")["flags"] == "FDTH"
    rows[-1]["released"] = "2023-02-12"
    assert signal(rows, day, "archive") is None
    assert (
        timeline(rows, ["2023-03-12", "2023-06-12"], "archive")["2023-06-12"]["flags"]
        == "FDTHQ"
    )


def test_no_trigger_not_oracle():
    days = [str(date(2021 + i // 12, 1 + i % 12, 12)) for i in range(11, 43)]
    rows = np.zeros((32, 4, 5))
    rows[0, 0] = [3, 2, 1, 1, -3]
    rows[1, 0] = [3, 0, 3, 2, 6]
    events = {days[0]: {"flags": ""}, days[1]: {"flags": "H"}}
    z = study(days, rows, 4, events)
    assert z["arms"]["H"]["net"] == -3 and z["ceiling"]["P"]["available"] == 1
    assert z["arms"]["H"]["mae_delta_pp"] == 6 / 128
    assert z["arms"]["same_year"]["net"] == -3
    assert not passes({"all": z}, True)
    assert study(days, rows, 4, {})["arms"]["H"]["slots"] == 0
