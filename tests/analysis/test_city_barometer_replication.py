from datetime import date

import pytest

from scripts.analysis.city_barometer_source import EN, TARGETS, no_trade_note, select
from scripts.analysis.city_breadth_source import BANDS
from scripts.analysis.run_city_barometer_replication import baseline, stage_rows
from src.analysis.six_month.contracts import add_months


@pytest.mark.parametrize("en", [False, True])
def test_select_month_columns_and_reject_duplicates(en):
    names = list(EN) if en else list(TARGETS)
    rows = [
        [k, "99.8", "110", v, "100.4", "112"]
        for k, v in zip(names[:4], names[4:], strict=True)
    ]
    rows.append(["not_a_target", "bad"])
    values = select([(rows, 3)], en, False, True)
    assert list(values.values()) == [99.8] * 4 + [100.4] * 4
    with pytest.raises(ValueError, match="ambiguous"):
        select([(rows + [rows[0]], 3)], en, False, True)
    with pytest.raises(ValueError, match="missing"):
        select([(rows[1:], 3)], en, False, True)
    rows[1][1] = "--"
    with pytest.raises(ValueError, match="monthly"):
        select([(rows, 3)], en, False, True)


def test_explicit_no_sale_only_in_size_table():
    assert no_trade_note("5．表格中若含“—”，表示本月无成交记录。")
    assert not no_trade_note("5．表格中若含“—”，表示数据暂缺。")
    rows = [[k, "99", "103", "100", "106", "101", "107"] for k in TARGETS]
    rows[0][3] = "--"
    with pytest.raises(ValueError, match="monthly"):
        select([(rows, 2)], False, True, False)
    values = select([(rows, 2)], False, True, True)
    assert [values[b][TARGETS[0]] for b in BANDS] == [99, None, 101]


def fixture():
    prices = {}
    bands = {b: {} for b in BANDS}
    for i in range(11):
        month = add_months(date(2013, 1, 1), i)
        at = add_months(month, 1).replace(day=16)
        prices[month] = at, dict.fromkeys(TARGETS, 100.5)
        for band in bands.values():
            band[month] = at, dict.fromkeys(TARGETS, 99.9)
    row = {
        "origin": "2013-05-12",
        "issued_on": "2013-05-12",
        "reference_month": "2013-03",
        "target_month": "2013-11",
        "label_ready": "2013-12-16",
        "basket": {"up": 16, "down": 0, "flat": 0, "available_on": "2013-04-16"},
    }
    return (prices, bands), row


def test_whole_affected_group_only_reverts_to_pivot():
    data, info = fixture()
    full = baseline(data, "initial", info)
    assert all(c["forecast_pct"]["union"] < 0 for c in full["cities"].values())
    data[1][BANDS[2]][date(2013, 1, 1)][1].pop("兰州")
    gap = baseline(data, "initial", info)
    assert gap["incomplete"] == ["northwest"]
    for k in TARGETS[:4]:
        assert gap["cities"][k] == full["cities"][k]
    for k in TARGETS[4:]:
        c = gap["cities"][k]
        assert c["forecast_pct"]["union"] == c["forecast_pct"]["pivot"] > 0
        assert c["warning"] is None


def test_reference_is_not_used_before_release_and_label_bound_is_checked():
    data, info = fixture()
    no_data = ({}, {})
    w = stage_rows(data, no_data, "initial", [info])[0]
    assert len(w["cities"]) == 8
    assert all(
        c["pooled"] is None and c["observed_sign"] == 1 for c in w["cities"].values()
    )
    with pytest.raises(ValueError, match="invalid replication clock"):
        stage_rows(data, data, "initial", [info])
    with pytest.raises(ValueError, match="unpaired"):
        stage_rows(data, no_data, "initial", [{**info, "label_ready": "2013-12-15"}])
    info["basket"]["available_on"] = "2013-05-13"
    with pytest.raises(ValueError, match="unreleased"):
        stage_rows(data, no_data, "initial", [info])
