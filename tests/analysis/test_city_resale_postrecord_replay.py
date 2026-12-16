"""Rescan dated revenue prefixes for each city; do not use the running record logic."""

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_postbend_replay import LAST as PARENT
from tests.analysis.test_city_resale_postbend_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_postflow_replay import bounds
from tests.analysis.test_city_resale_postyear_replay import LAST as INCOME
from tests.analysis.test_city_resale_postyear_replay import SHA as INCOME_SHA

LAST = "city-resale-postrecord-20261216-v1.json"
SHA = "35ac5721ebca31bf8a5c91179cb30260b560dfdc2676ddaad69c32fb8ce79af1"


def observations(g, prior):
    sides = {c: k for k in ("primary", "other48", "market16") for c in g["groups"][k]}
    rows = []
    for w in g["windows"]:
        t = w["origin"]
        for k, r in prior.get(t, {}).items():
            if "ratios" not in r:
                continue
            f = w["cities"][k]["forecast_pct"]["A"]
            h = 1 if f > 0 else -1
            v = bounds(r["ratios"][0], -h)
            rows.append((t, k, r["month"], sides[k], h, min(v), max(v)))
    return rows


def facts(rows, current, local):
    t, k, m, tag, h, low, _ = current
    same = [r for r in rows if r[4] == h and (not local or r[3] == tag)]
    history = [r for r in same if r[0] < t and r[2] < m]
    peers = [r for r in same if r[0] == t and r[1] != k]
    fresh = not any(r[0] < t and r[2] == m for r in same)
    best = max((r[-1] for r in history), default=None)
    first = min((r[2] for r in history), default=None)
    return {
        "peers": len(peers),
        "history": len(history),
        "fresh": fresh,
        "first": first,
        "record": list(best.as_integer_ratio()) if best is not None else None,
        "seasoned": any(ix(m) - ix(r[2]) >= 12 for r in history),
        "winner": all(low > r[-1] for r in peers),
        "signal": fresh
        and bool(history)
        and low > h
        and all(low > r[-1] for r in history),
    }


def rebuild(rows):
    moves = {}
    for r in rows:
        local = facts(rows, r, True)
        broad = facts(rows, r, False)
        actions = ""
        if local["signal"]:
            actions = "B"
            if local["winner"]:
                actions = "PBC" if local["seasoned"] else "PB"
        if broad["signal"] and broad["winner"]:
            actions += "D"
        moves.setdefault(r[0], {})[r[1]] = {
            "actions": actions,
            "month": r[2],
            "local": local,
            "overall": broad,
        }
    return moves


def sensitivity(rows, labels, city=None, month=None):
    reduced = [r for r in rows if r[1] != city and r[2] != month]
    changed = []
    for r in reduced:
        values = facts(reduced, r, False)
        if values["winner"] and values["signal"]:
            y = labels[r[0], r[1]] * r[4]
            changed.append((r[0][:7], r[1], int(y < 0) - int(y > 0)))
    return sorted(changed)


def check_slices(z):
    for tag, v in z["signal"].items():
        seq = [r for r in z["audit"][tag]["ledger"] if "P" in r["actions"]]
        for name in ("广州", "杭州", "outside", "first"):
            if name == "first":
                subset = [
                    r
                    for r in seq
                    if not any(
                        x["city"] == r["city"] and x["origin"] < r["origin"]
                        for x in seq
                    )
                ]
            elif name == "outside":
                subset = [
                    r for r in seq if r["origin"][:7] not in ("2026-01", "2026-02")
                ]
            else:
                subset = [r for r in seq if r["city"] != name]
            assert v[name]["n"] == len(subset)
            assert v[name]["net"] == sum(r["net"] for r in subset)
            assert v[name]["delta"] == pytest.approx(sum(r["delta"] for r in subset))


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_postrecord():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["inputs"][INCOME] == INCOME_SHA
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        prior = load(INCOME, INCOME_SHA)["publication_proxy"][stage]
        for target, old in [(z, prior), (z["delayed"], prior["delayed"])]:
            rows = observations(g, old["rows"])
            moves = rebuild(rows)
            assert moves == target["rows"]
            verify_stats(target, g, labels, moves)
            check_slices(target)
            if target is z:
                verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_pooled_alarm_anchor_sensitivity():
    """Rebuild the entire history, not just the list of alerts, after exclusions."""
    doc = load(LAST, SHA)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        prior = load(INCOME, INCOME_SHA)["publication_proxy"][stage]
        rows = observations(g, prior["rows"])
        labels = outcomes(stage, g, prices, dates)
        rescued = [("2026-01", "广州", 1), ("2026-02", "广州", 1)]
        assert sensitivity(rows, labels) == rescued
        assert sensitivity(rows, labels, city="广州") == []
        false = [
            ("2025-06" if stage == "initial" else "2025-05", "深圳", -1),
            ("2025-12", "广州", -1),
        ]
        no_city = [("2024-05", "无锡", -1)] if stage == "initial" else []
        no_first = [] if stage == "initial" else [("2024-08", "杭州", -1)]
        assert sensitivity(rows, labels, city="杭州") == no_city + false + rescued
        assert sensitivity(rows, labels, month="2024-02") == no_first + false + rescued
