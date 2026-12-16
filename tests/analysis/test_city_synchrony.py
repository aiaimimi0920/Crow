from copy import deepcopy
from dataclasses import replace
from datetime import date

import pytest

from scripts.analysis.city_breadth import update_panel
from scripts.analysis.city_market import Release
from scripts.analysis.city_rolling import Bulletin
from scripts.analysis.city_synchrony import calls, decision, evaluate, expand, forward
from scripts.analysis.run_city_pivot import compare
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

END = date(2026, 12, 12)
C = TRAIN_CITIES[0]


def fixture(start=date(2013, 1, 1)):
    rows = []
    for i in range(16):
        m = add_months(start, i)
        day = add_months(m, 1).replace(day=16)
        values = {
            k: 99 if (i + j) % 4 == 2 else 100.8 for j, k in enumerate(TRAIN_CITIES)
        }
        rows.append(Bulletin(Release(m, END, values, False), day))
    days = [r.release.month.replace(day=12) for r in rows[7:-6]]
    timing = update_panel(rows, days, END, "publication_proxy")
    prior = {}
    for stage in ("initial", "revision"):
        ws = compare(rows, timing, stage, "publication_proxy")
        for w in ws:
            for c in w["cities"].values():
                c["forecast_pct"]["pivot"] = c["forecast_pct"].pop("candidate")
        prior[stage] = {"windows": ws}
    return rows, prior


@pytest.mark.parametrize("votes", range(4))
@pytest.mark.parametrize("sign", (-1, 1))
def test_strict_peer_majority_excludes_self_and_neutral(votes, sign):
    trend = dict.fromkeys(TRAIN_CITIES, -2 * sign)
    latest = {k: 100 + sign if i <= votes else 100 for i, k in enumerate(TRAIN_CITIES)}
    out = calls(trend, latest)
    assert out[C]["votes"] == votes
    assert out[C]["forecast_pct"]["pivot"] == sign
    assert out[C]["forecast_pct"]["candidate"] == (sign if votes >= 2 else -2 * sign)
    for a in (0, 2 * sign):
        trend[C] = a
        assert calls(trend, latest)[C]["forecast_pct"]["candidate"] == a
    latest[C] = 100
    assert calls(trend, latest)[C]["votes"] == 0


def test_three_extra_starts_per_segment_not_across_gap():
    a, left = fixture()
    b, right = fixture(date(2017, 8, 1))
    both = {k: {"windows": left[k]["windows"] + right[k]["windows"]} for k in left}
    out = expand([a, b], both, "publication_proxy", END)
    for stage, ws in out.items():
        assert len(ws) == 12
        assert [w["origin"][:7] for w in ws if w["added"]] == [
            "2013-05",
            "2013-06",
            "2013-07",
            "2017-12",
            "2018-01",
            "2018-02",
        ]
        assert ws[0]["issued_on"] == (
            "2013-05-12" if stage == "initial" else "2013-05-16"
        )
        assert ws[0]["target_month"] == "2013-11"
    with pytest.raises(ValueError, match="segments"):
        expand([a + b], both, "publication_proxy", END)
    with pytest.raises(ValueError, match="duplicate"):
        expand([a, a], both, "publication_proxy", END)


def test_backfill_blocks_history_and_no_scoring_leak():
    rows, prior = fixture()
    strict = expand([rows], {k: {"windows": []} for k in prior}, "retrieval", END)
    assert strict == {"initial": [], "revision": []}
    orig = expand([rows], prior, "publication_proxy", END)
    modified = deepcopy(rows)
    modified[7].release.indices[C] = 103
    early = {k: {"windows": []} for k in prior}
    changed = expand([modified[:13]], early, "publication_proxy", END)
    for stage in prior:
        x, y = [s[stage][0]["cities"][C] for s in (orig, changed)]
        assert x["forecast_pct"] == y["forecast_pct"]
        assert x["observed_pct"] != y["observed_pct"]
    prior["initial"]["windows"][0]["cities"][C]["observed_pct"] += 1
    with pytest.raises(ValueError, match="targets"):
        expand([rows], prior, "publication_proxy", END)


def test_forward_excludes_unreleased_values():
    rows, prior = fixture()
    ref = prior["initial"]["windows"][0]
    ref.update(accuracy=None, clock="retrieval")
    at = date.fromisoformat(ref["origin"])
    with pytest.raises(ValueError, match="observation"):
        forward(rows, at, ref)
    dated = [
        replace(b, release=replace(b.release, available=b.published)) for b in rows
    ]
    out = forward(dated, at, ref)
    dated[6].release.indices[C] = 88
    assert out == forward(dated, at, ref)
    assert out["accuracy"] is None and "observed_pct" not in out["cities"][C]


def test_no_favorable_selection_from_empty_panels_and_vote_accounting():
    empty = evaluate([], True)
    blank = {"initial": empty, "revision": empty}
    assert not decision({"aggregate": blank, "sizes": {}})["retain_comparison"]
    rows, prior = fixture()
    ws = expand([rows], prior, "publication_proxy", END)["initial"]
    out = evaluate(ws, False)
    assert out["added"]["overall"]["n"] == out["reviewed"]["overall"]["n"] == 12
    votes = out["all"]["pivot_by_votes"]
    assert sum(v["net"] for v in votes.values()) == out["all"]["pivot_change"]["net"]
    assert votes[2]["net"] + votes[3]["net"] == out["all"]["overall"]["net"]
