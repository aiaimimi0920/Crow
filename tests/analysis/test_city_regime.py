"""Synthetic-only tests for dual city signals and early index provenance."""

from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime
from math import expm1

import pytest

from scripts.analysis import city_regime_history as history
from scripts.analysis import run_city_regime as cli
from scripts.analysis.city_market import Release
from scripts.analysis.city_regime import classify, outcome, period, signal, summarize
from scripts.analysis.city_rolling import Bulletin, replay
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months


def sample(own, peers):
    return {
        "北京": own,
        **{city: [v] * 6 for city, v in zip(TRAIN_CITIES[1:], peers, strict=True)},
    }


@pytest.mark.parametrize("direction", [1, -1])
def test_local_peer_consensus_uses_signed_log_speeds_and_excludes_self(direction):
    d = direction * 0.02
    both = signal(sample([d] * 6, [d, d, -d]), "北京")
    assert both["state"] == "continue" and both["weight"] == 0.75
    assert both["scenario_pct"]["joint"] == pytest.approx(100 * expm1(4.5 * d))
    mixed = signal(sample([d] * 6, [-d, 0, d]), "北京")
    assert mixed["peer_speed"] == 0 and mixed["peer_vote"] == -1
    assert mixed["local_vote"] == 1 and mixed["state"] == "uncertain"
    assert mixed["scenario_pct"]["joint"] == mixed["scenario_pct"]["half_guard"]
    assert mixed["scenario_pct"]["local_only"] != mixed["scenario_pct"]["peer_only"]
    slow = signal(sample([0, 0, d / 2, d, d, d], [0, 0, d]), "北京")
    assert slow["weight"] == 0.25 and slow["state"] == "slow"
    assert slow["scenario_pct"]["joint"] == pytest.approx(100 * expm1(1.5 * 0.75 * d))


def test_equal_vote_flat_reversal_and_missing_peer():
    neutral = signal(sample([0.02] * 6, [0.01] * 3), "北京")
    assert neutral["peer_vote"] == 0 and neutral["weight"] == 0.5
    for moves, state in (([0] * 6, "flat"), ([-0.01, -0.01] + [0.01] * 4, "reverse")):
        s = signal(sample(moves, [0.02] * 3), "北京")
        assert s["state"] == state and set(s["scenario_pct"].values()) == {0}
    bad = sample([0.02] * 6, [0] * 3)
    del bad["武汉"]
    with pytest.raises(ValueError, match="four"):
        signal(bad, "北京")


def test_outcome_has_no_direction_for_flat_and_includes_exact_threshold():
    assert outcome(0, 5) is None
    assert outcome(-0.02, 0) == "slow"
    assert outcome(0.02, 100 * expm1(0.06)) == "continue"
    assert outcome(-0.02, 100 * expm1(-0.06)) == "continue"
    assert outcome(0.02, -0.1) == "reverse"


def records():
    rows = []
    for i in range(24):
        m = add_months(date(2021, 1, 1), i)
        pub = add_months(m, 1).replace(day=16)
        rows.append(
            Bulletin(Release(m, pub, dict.fromkeys(TRAIN_CITIES, 101), True), pub)
        )
    return rows


def run(rows, clock="retrieval", as_of=cli.AS_OF):
    b = replay(rows, date(2021, 8, 1), date(2022, 2, 1), as_of, clock=clock, day=12)
    return classify(rows, b)


def test_current_target_and_unpublished_bridge_cannot_change_signals():
    r = records()
    old = run(r)[0]["cities"]
    changed = [
        v
        if i < 6
        else replace(
            v, release=replace(v.release, indices=dict.fromkeys(TRAIN_CITIES, 96))
        )
        for i, v in enumerate(r)
    ]
    new = run(changed)[0]["cities"]
    for k, c in old.items():
        assert new[k]["scenario_pct"] == c["scenario_pct"]
        assert new[k]["state"] == c["state"] == "continue"
        assert new[k]["outcome"] == "reverse" and c["outcome"] == "continue"
    pending = run(r, as_of=date(2022, 2, 12))[0]["cities"]["北京"]
    assert pending["scenario_pct"] == old["北京"]["scenario_pct"]
    assert pending["outcome"] is None and pending["errors_pp"] is None
    r[3] = replace(r[3], release=replace(r[3].release, available=date(2021, 8, 13)))
    assert run(r)[0]["status"] == "incomplete_history"
    assert run(r, "publication_proxy")[0]["cities"] == old


def test_strict_empty_metrics_and_paired_summary_denominators():
    r = records()
    late = [replace(v, release=replace(v.release, available=cli.AS_OF)) for v in r]
    stats = summarize(run(late))
    assert stats["overall"]["n"] == 0 and stats["overall"]["delta_pp"] is None
    assert stats["overall"]["mae_pp"]["joint"] is None
    assert stats["classification"]["n"] == 0
    stats = summarize(run(late, "publication_proxy"))
    assert stats["adjusted_only"]["better"] == 28
    assert stats["classification"] == {
        "n": 28,
        "correct": 28,
        "always_continue_correct": 28,
    }
    assert sum(v["n"] for v in stats["phases"].values()) == 28
    assert set(stats["excluding_origin_year"]) == {"2021", "2022"}


def test_gate_rejects_missing_early_period_and_changes_to_frozen_values(tmp_path):
    w = run(records())
    altered = deepcopy(w)
    altered[0]["cities"]["温州"]["scenario_pct"]["half_guard"] += 0.1
    with pytest.raises(ValueError, match="comparator"):
        cli._check(altered, w)
    panels = {
        k: {"periods": {"reviewed": summarize(w), "earlier_only": summarize(w)}}
        for k in ("day_12", "month_end")
    }
    assert cli.decision(panels)["candidate_for_further_validation"]
    panels["day_12"]["periods"]["earlier_only"] = summarize([])
    assert not cli.decision(panels)["candidate_for_further_validation"]
    path = tmp_path / "frozen.json"
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="changed"):
        cli._verified(path, cli.HISTORY_SHA)


def test_partition_uses_target_for_early_and_origin_for_reviewed():
    assert period({"target_month": "2017-07", "origin": "2017-01-12"}) == "earlier_only"
    assert period({"target_month": "2017-08", "origin": "2017-02-12"}) == "boundary"
    assert period({"target_month": "2018-09", "origin": "2018-03-12"}) == "reviewed"


STAMP = datetime(2026, 12, 12, tzinfo=history.BEIJING)


def table(header, english=False):
    a, b, c, d = history.EN_CITIES if english else TRAIN_CITIES
    body = [[a, 98, 122, 105, b, 99, 124, 111], [c, 100, 121, 103, d, 101, 129, 114]]
    return (
        "<table>"
        + "".join(
            "<tr>" + "".join(f"<td>{x}</td>" for x in row) + "</tr>"
            for row in header + body
        )
        + "</table>"
    )


def test_reprint_requires_both_distinct_sources_and_uses_later_day():
    pages = history.SOURCES["2017-02"]
    document = table(
        [
            ["表4：2017年2月70个大中城市二手住宅价格指数"],
            ["城市", "二手住宅价格指数"] * 2,
            ["环比", "同比", "定基"] * 2,
            ["上月=100", "上年同月=100", "2015年=100"] * 2,
        ]
    )
    a = (pages[0], ("国家统计局2017-03-20" + document).encode("gb18030"), STAMP)
    b = (pages[1], ("2017-03-18" + document).encode(), STAMP)
    result = history.extract("2017-02", [a, b])
    assert (
        result["public_by_day"] == "2017-03-20"
        and result["kind"] == "cross_checked_reprints"
    )
    assert result["city_indices"]["北京"] == 98
    with pytest.raises(ValueError, match="sources"):
        history.extract("2017-02", [a])
    for old, new in ((b">98<", b">96<"), (b"2017-03", b"2017-04"), (b"=100", b"=101")):
        with pytest.raises(ValueError):
            history.extract("2017-02", [a, (b[0], b[1].replace(old, new), STAMP)])


def test_english_requires_specific_month_and_second_hand_column_heading():
    url = history.SOURCES["2015-09"][0]
    page = (
        "Cities in September 2015 National Bureau of Statistics of China 2015-10-23 16:18"
        + table(
            [
                [
                    "Sales Price Indices of Residential Buildings in 70 Large and Medium-Sized Cities"
                ],
                ["Table III"],
                ["Cities", "Price Indices of Second-Hand Residential Buildings"] * 2,
                ["M/M", "Y/Y", "Fixed Base"] * 2,
                [""] * 8,
            ],
            True,
        )
    )
    result = history.extract("2015-09", [(url, page.encode(), STAMP)])
    assert result["city_indices"]["武汉"] == 99
    for token in ("M/M", "September", "Second-Hand", "Table III"):
        with pytest.raises(ValueError):
            history.extract(
                "2015-09", [(url, page.replace(token, "other").encode(), STAMP)]
            )
