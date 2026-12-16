"""No network or real outcomes: synthetic path, visibility and source checks."""

from copy import deepcopy
from dataclasses import replace
from datetime import date
from math import expm1, fsum, log
from statistics import mean

import pytest

from scripts.analysis import city_path_history as history
from scripts.analysis import run_city_path as cli
from scripts.analysis.city_market import Release
from scripts.analysis.city_path import allocate, decision, project, summarize
from scripts.analysis.city_rolling import Bulletin
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


@pytest.mark.parametrize(("lag", "k", "tail"), [(1, 3, 0.25), (2, 2, 0.375)])
@pytest.mark.parametrize("d", [-0.012, 0.012])
def test_joint_moves_are_paid_back_in_log_space(lag, k, tail, d):
    for state, near, far in (
        ("continue", 0.75, tail),
        ("slow", 0.25, 1 - tail),
        ("uncertain", 0.5, 0.5),
    ):
        paths = allocate(d, state, lag)
        assert paths["joint_shape"] == pytest.approx(
            [near * d] * k + [far * d] * (6 - k)
        )
        assert paths["front_all"] == pytest.approx(
            [0.75 * d] * k + [tail * d] * (6 - k)
        )
        assert all(fsum(moves) == pytest.approx(3 * d) for moves in paths.values())
        decay = paths["normalized_decay"]
        assert decay[1] / decay[0] == pytest.approx(2 ** (-1 / 6))
        assert decay == allocate(d, state, 3 - lag)["normalized_decay"]


def test_protection_is_never_overridden_and_unknown_state_fails():
    for state in ("reverse", "flat"):
        assert all(moves == [0.0] * 6 for moves in allocate(0.1, state, 2).values())
    for lag, state in ((0, "continue"), (3, "slow"), (1, "unknown")):
        with pytest.raises(ValueError, match="lag or trend"):
            allocate(0.01, state, lag)


def series(n=19):
    rows = []
    for i in range(n):
        month = add_months(date(2011, 6, 1), i)
        pub = add_months(month, 1).replace(day=18)
        rows.append(
            Bulletin(Release(month, pub, dict.fromkeys(TRAIN_CITIES, 101.0), True), pub)
        )
    return rows


def test_disjoint_cohort_requires_whole_windows_on_both_schedules():
    for day, lag in ((12, 2), (None, 1)):
        assert cli.early_windows(series(13), "retrieval", day) == []
        data = cli.early_windows(series(), "retrieval", day)
        assert len(data) == 6
        assert data[0]["origin"][:7] == "2012-01"
        assert data[-1]["target_month"] == "2012-12"
        assert {w["lag"] for w in data} == {lag}
        reviewed = cli.panel(data)
        assert reviewed["overall"]["n"] == 24
        assert reviewed["excluding_origin_year"] == {"2012": None}
        assert all(g["n"] == 4 for g in reviewed["phases"].values())


def test_changes_after_last_visible_month_only_change_errors():
    rows = series()
    altered = [
        r
        if i < 6
        else replace(
            r, release=replace(r.release, indices=dict.fromkeys(TRAIN_CITIES, 95.0))
        )
        for i, r in enumerate(rows)
    ]
    a, b = [
        project(cli.early_windows(v, "retrieval", 12)[0])["cities"]["北京"]
        for v in (rows, altered)
    ]
    assert a["predicted_log"] == b["predicted_log"]
    assert a["observed_pct"] == pytest.approx(100 * (1.01**6 - 1))
    assert b["observed_pct"] == pytest.approx(100 * (0.95**6 - 1))
    assert a["loss_pp"] != b["loss_pp"]


def test_loss_is_compounded_cumulative_path_with_separate_tail():
    w = project(cli.early_windows(series(), "retrieval", 12)[0])
    c = w["cities"]["北京"]
    d = log(1.01)
    loss = c["loss_pp"]["joint_shape"]
    expected = [
        100 * abs(1.01**j - 1.01 ** (0.75 * min(j, 2) + 0.375 * max(0, j - 2)))
        for j in range(1, 7)
    ]
    assert loss["cumulative"] == pytest.approx(expected)
    assert loss["path"] == pytest.approx(mean(expected))
    assert loss["first_five"] == pytest.approx(mean(expected[:5]))
    assert loss["single"][-1] == pytest.approx(100 * abs(expm1(0.375 * d) - 0.01))
    assert loss["tail"] == pytest.approx(100 * abs(1.01**4 - 1.01**1.5))
    assert len({v[-1] for v in c["cumulative_pct"].values()}) == 1
    assert len({v["cumulative"][-1] for v in c["loss_pp"].values()}) == 1


def test_unavailable_history_and_pending_targets_are_not_scored():
    rows = [
        replace(b, release=replace(b.release, available=cli.AS_OF)) for b in series()
    ]
    strict = cli.panel(cli.early_windows(rows, "retrieval", 12))
    assert strict["origin_counts"] == {"no_index_visible": 6}
    assert strict["overall"]["delta_pp"] is None
    data = cli.early_windows(rows, "publication_proxy", 12)
    w = deepcopy(data[0])
    w["status"] = "target_unavailable"
    with pytest.raises(ValueError, match="pending"):
        project(w)
    for c in w["cities"].values():
        c["observed_log"] = c["observed_pct"] = None
    pending = project(w)
    assert pending["cities"]["北京"]["loss_pp"] is None
    assert summarize([pending])["overall"]["n"] == 0


def test_rejects_changed_previous_forecast_and_short_labels():
    w = cli.early_windows(series(), "retrieval", 12)[0]
    c = w["cities"]["北京"]
    c["predicted_log"]["joint"][1] += 1
    with pytest.raises(ValueError, match="near-term"):
        project(w)
    w = cli.early_windows(series(), "retrieval", 12)[0]
    w["cities"]["温州"]["scenario_pct"]["half_guard"] += 0.1
    with pytest.raises(ValueError, match="endpoint"):
        project(w)
    w = cli.early_windows(series(), "retrieval", 12)[0]
    w["cities"]["武汉"]["observed_log"].pop()
    with pytest.raises(ValueError, match="six observed"):
        project(w)


def test_grouped_sampling_refuses_missing_origins():
    data = cli.early_windows(series(39), "retrieval", 12)
    paths = [project(w) for w in data]
    with pytest.raises(ValueError, match="nonconsecutive"):
        cli.sensitivity(paths[:2] + paths[3:])
    with pytest.raises(ValueError, match="complete"):
        cli.sensitivity(paths[:6])


def test_rule_must_beat_blind_front_loading_and_have_new_time():
    p = cli.panel(cli.early_windows(series(), "retrieval", 12))
    assert p["overall"]["delta_pp"] < 0
    assert p["overall"]["delta_vs_front_all_pp"] == 0
    old = {"day_12": p, "month_end": p}
    assert not decision(old, old)["checks"]["beats_front_all"]
    p["overall"]["delta_vs_front_all_pp"] = -0.01
    assert decision(old, old)["candidate_for_further_validation"]
    new = cli.panel(cli.early_windows(series(18), "retrieval", 12))
    assert not decision(old, {"day_12": new})["candidate_for_further_validation"]
    assert not decision(old, {"day_12": summarize([])})[
        "candidate_for_further_validation"
    ]


def table(rows):
    return (
        "<table>"
        + "".join(
            "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>" for row in rows
        )
        + "</table>"
    )


def reprints():
    title = "表3：2012年12月70个大中城市二手住宅价格指数"
    rows = [
        ["城市", "二手住宅价格指数"] * 2,
        ["环比", "同比", "定基"] * 2,
        ["北 京", 101, 111, 118, "温　　州", 99, 129, 130],
        ["武汉", 98, 120, 136, "宜昌", 97, 112, 117],
    ]
    rows += [["甲", 100, 110, 111, "乙", 101, 109, 110]] * 33
    pages = []
    for i, url in enumerate(history.SOURCES["2012-12"]):
        meta = {"source_url": url, "retrieved_at": f"2026-12-12T10:0{i}:00+08:00"}
        html = "国家统计局" + history.MARKERS["2012-12"][i] + "环比以上月价格为100"
        html += (
            title + table(rows)
            if i
            else "<table><tr><td>" + table([[title], *rows]) + "</td></tr></table>"
        )
        pages.append((meta, html.encode("gb18030" if i else "utf-8")))
    return pages


def test_legacy_nested_reprint_reads_both_panels_and_latest_download():
    r = history.extract("2012-12", reprints())
    assert r["city_indices"] == {"北京": 101, "温州": 99, "武汉": 98, "宜昌": 97}
    assert r["public_by_day"] == "2013-01-18"
    assert r["input_available_at"] == "2026-12-12T10:01:00+08:00"
    assert r["historical_vintage_verified"] is False


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("二手住宅", "新建住宅"),
        ("环比", "同比"),
        ("2012年12月", "2012年11月"),
        ("温　　州", "甲"),
        (">99<", ">101<"),
        ("国家统计局", "其他"),
        ("2013-01-18", "2013-02-18"),
    ],
)
def test_bad_dates_identity_disagreement_or_missing_city_fail(before, after):
    pages = reprints()
    meta, raw = pages[0]
    pages[0] = (meta, raw.replace(before.encode(), after.encode()))
    with pytest.raises(ValueError):
        history.extract("2012-12", pages)


def test_fragment_exception_is_not_a_general_truncation_policy():
    text = history.MARKERS["2012-02"][1] + "<table><tr><td>北京</td></tr>"
    with pytest.raises(ValueError, match="fragment"):
        history._parse("2012-02", 1, text.encode())
    pages = reprints()
    pages[0][0]["final"] = "https://example.org"
    with pytest.raises(ValueError, match="redirect"):
        history.extract("2012-12", pages)
