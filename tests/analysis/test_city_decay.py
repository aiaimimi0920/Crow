"""Synthetic-only tests: no network requests and no archived outcomes."""

from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime
from math import expm1, log
from statistics import mean

import pytest

from scripts.analysis import city_decay_history as history
from scripts.analysis import run_city_decay as cli
from scripts.analysis.city_decay import expand, matched, paths, pct, swap
from scripts.analysis.city_decay_metrics import decision, period, summarize
from scripts.analysis.city_decay_stability import _matrix, blocks
from scripts.analysis.city_market import Release
from scripts.analysis.city_regime import classify
from scripts.analysis.city_rolling import Bulletin, replay
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


@pytest.mark.parametrize("d", [0.02, -0.02])
def test_age_not_origin_offset_and_equal_total_control(d):
    early = paths(d, "continue", 0.75, 1)
    late = paths(d, "continue", 0.75, 2)
    assert early["decay"][1:] == late["decay"][:-1]
    assert early["decay"][0] == pytest.approx(d * 2 ** (-2 / 6))
    assert late["decay"][0] == pytest.approx(d * 2 ** (-3 / 6))
    assert late["decay"][3] == d / 2
    assert late["decay"][-1] == pytest.approx(early["decay"][0] / 2)
    assert pct(late["decay"]) == pytest.approx(pct(late["equal_total"]))
    assert len(set(late["equal_total"])) == 1 and late["decay"] != late["equal_total"]
    assert pct(late["half_guard"]) == pytest.approx(100 * expm1(3 * d))
    with pytest.raises(ValueError, match="lag"):
        paths(d, "continue", 0.75, 3)


def test_protected_trends_are_flat_under_all_paths():
    for state in ("reverse", "flat"):
        assert all(not any(v) for v in paths(0.01, state, 0, 1).values())


def records():
    rows = []
    for i in range(26):
        m = add_months(date(2021, 1, 1), i)
        pub = add_months(m, 1).replace(day=16)
        rows.append(
            Bulletin(Release(m, pub, dict.fromkeys(TRAIN_CITIES, 101), True), pub)
        )
    return rows


def replay_paths(rows, day=12, as_of=cli.AS_OF, clock="retrieval"):
    panel = replay(
        rows, date(2021, 8, 1), date(2022, 2, 1), as_of, clock=clock, day=day
    )
    return expand(rows, classify(rows, panel))


def test_unpublished_bridge_and_future_do_not_change_predictions():
    original = records()
    old = replay_paths(original)[0]
    assert old["ages"] == [3, 4, 5, 6, 7, 8]
    altered = [
        v
        if i < 6
        else replace(
            v, release=replace(v.release, indices=dict.fromkeys(TRAIN_CITIES, 90))
        )
        for i, v in enumerate(original)
    ]
    new = replay_paths(altered)[0]
    for k, c in old["cities"].items():
        assert new["cities"][k]["predicted_log"] == c["predicted_log"]
        assert new["cities"][k]["observed_pct"] == pytest.approx(100 * (0.9**6 - 1))
    pending = replay_paths(original, as_of=date(2022, 2, 12))
    assert (
        pending[0]["cities"]["北京"]["scenario_pct"]
        == old["cities"]["北京"]["scenario_pct"]
    )
    for w in pending:
        for cell in w["cities"].values():
            assert cell["observed_log"] is cell["errors_pp"] is None
    assert summarize(pending)["timeline"]["shape_delta_pp"] is None


def test_retrieval_empty_does_not_consult_proxy():
    late = [
        replace(v, release=replace(v.release, available=cli.AS_OF)) for v in records()
    ]
    days = replay_paths(late)
    assert summarize(days)["overall"]["mae_pp"]["decay"] is None
    assert matched(replay_paths(late, None), days)["all"]["n"] == 0
    assert (
        summarize(replay_paths(late, clock="publication_proxy"))["overall"]["n"] == 28
    )


def test_front_and_back_half_compound_separately_and_path_uses_cumulative_errors():
    r = records()
    for i in range(11, 14):
        r[i] = replace(
            r[i], release=replace(r[i].release, indices=dict.fromkeys(TRAIN_CITIES, 99))
        )
    w = replay_paths(r)[0]
    t = summarize([w])["timeline"]
    assert t["first_three_mae_pp"]["flat"] == pytest.approx(100 * (1.01**3 - 1))
    assert t["last_three_mae_pp"]["flat"] == pytest.approx(100 * (1 - 0.99**3))
    assert t["cumulative_mae_pp"][5]["flat"] == pytest.approx(100 * (1 - 0.9999**3))
    assert t["single_mae_pp"][5]["flat"] == pytest.approx(1)
    assert t["path_mae_pp"]["flat"] == pytest.approx(
        mean(v["flat"] for v in t["cumulative_mae_pp"])
    )


def test_same_signal_matches_once_and_swap_is_symmetric():
    r = records()
    # Month-end August drops September and the next 12th adds March.
    for i, x in ((8, 104), (14, 96)):
        r[i] = replace(
            r[i], release=replace(r[i].release, indices=dict.fromkeys(TRAIN_CITIES, x))
        )
    ends, days = replay_paths(r, None), replay_paths(r)
    result = matched(ends, days)["all"]
    assert result["n"] == 24 and set(result["single_month_mae_pp"]) == set(range(2, 9))
    left, right = ends[0]["cities"]["北京"], days[1]["cities"]["北京"]
    parts = swap(left, right)
    assert parts["shift"] != 0
    assert parts["remove_early"] + parts["add_late"] == pytest.approx(parts["shift"])

    def delta(y):
        return abs(100 * (1.01**4.5 - 1) - y) - abs(100 * (1.01**3 - 1) - y)

    base = 1.01**5
    assert parts["remove_early"] == pytest.approx(
        (
            delta(100 * (base - 1))
            - delta(100 * (base * 1.04 - 1))
            + delta(100 * (base * 0.96 - 1))
            - delta(100 * (base * 1.04 * 0.96 - 1))
        )
        / 2
    )
    bad = deepcopy(right)
    bad["observed_log"][0] = log(1.05)
    with pytest.raises(ValueError, match="overlapping"):
        swap(left, bad)
    assert matched(ends[:1], days[2:])["all"]["n"] == 0


def test_block_sampling_preserves_full_cycles_and_pairing():
    v = [0, 1, 2, 3, 4, 5, 6]
    paired = {"a": v, "b": [x + 3 for x in v]}
    full = blocks(paired, 7, 100)
    assert set(full["a"].values()) == {3}
    partial = blocks(paired, 3, 100)
    assert partial["a"]["p025_pp"] < 3 < partial["a"]["p975_pp"]
    for k in partial["a"]:
        assert partial["b"][k] == pytest.approx(partial["a"][k] + 3)
    with pytest.raises(ValueError, match="unpaired"):
        blocks({"a": v, "b": v[:-1]}, 3)


def test_block_cohort_refuses_skipped_vintages():
    ends, days = replay_paths(records(), None), replay_paths(records())
    matrix = _matrix(ends, days)
    assert len(matrix) == 6
    assert matrix[0]["cities"]["北京"]["late_minus_early"] == pytest.approx(0)
    with pytest.raises(ValueError, match="consecutive"):
        _matrix(ends[:-1], days[1:])


def test_retention_gate_and_cutoffs_require_early_time_and_path_improvement():
    assert period({"target_month": "2014-12", "origin": "2014-06-12"}) == "earlier_only"
    assert period({"target_month": "2015-01", "origin": "2014-07-12"}) == "boundary"
    assert period({"target_month": "2016-02", "origin": "2015-08-12"}) == "reviewed"
    data = summarize(replay_paths(records()))
    proxy = {
        s: {"periods": {"reviewed": data, "earlier_only": data}}
        for s in ("day_12", "month_end")
    }
    assert decision(proxy)["candidate_for_further_validation"]
    proxy["day_12"]["periods"]["earlier_only"] = summarize([])
    assert not decision(proxy)["checks"]["earlier_day_12"]
    data["timeline"]["shape_delta_pp"] = 0
    assert not decision(proxy)["checks"]["path_vs_equal_total"]


def page(year, month):
    header = [["城市", "二手住宅价格指数"] * 2, ["环比", "同比", "定基"] * 2]
    base = "环比以上月价格为100"
    if year == 2014:
        header.append(["上月=100", "上年同月=100", "2010年=100"] * 2)
        base = ""
    rows = header + [
        ["北京", 99, 107, 130, "武汉", 98, 110, 114],
        ["宜昌", 97, 106, 120, "温州", 96, 119, 124],
    ]
    rows += [["甲", 99, 120, 125, "乙", 98, 134, 148]] * 33
    title = f"表3：{year}年{month}月70个大中城市二手住宅价格指数"
    return (
        title
        + "<table>"
        + "".join(
            "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows
        )
        + "</table>"
        + base
    )


def test_legacy_reprint_pair_requires_attribution_identity_and_footnote():
    stamp = datetime(2026, 12, 12, tzinfo=history.BEIJING)
    text = "国家统计局2013年07月18日" + page(2013, 6)
    a, b = history.SOURCES["2013-06"]
    first = (a, text.encode(), stamp)

    def parse(second):
        return history.extract("2013-06", [first, (b, second.encode("gb18030"), stamp)])

    assert parse(text)["city_indices"]["北京"] == 99
    for old, new in (
        ("以上月价格", "以上年同月价格"),
        ("国家统计局", "其他"),
        (">99<", ">91<"),
        ("二手住宅", "新建住宅"),
    ):
        with pytest.raises(ValueError):
            parse(text.replace(old, new))


def test_direct_report_rejects_misdated_or_ambiguous_headers():
    stamp = datetime(2026, 12, 12, tzinfo=history.BEIJING)
    url = history.SOURCES["2014-12"][0]
    text = "2015/01/18 09:30" + page(2014, 12)

    def parse(value):
        return history.extract("2014-12", [(url, value.encode(), stamp)])

    assert parse(text)["public_by_day"] == "2015-01-18"
    for old, new in (
        ("2015/01", "2015/02"),
        ("上月=100", "上年同月=100"),
        ("表3", "表2"),
        ("环比", "同比"),
    ):
        with pytest.raises(ValueError):
            parse(text.replace(old, new))
