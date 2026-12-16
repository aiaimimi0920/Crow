"""Independently run a forward state machine for all four alarm histories."""

from collections import Counter

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_gzjoint_replay import LAST as PARENT
from tests.analysis.test_city_resale_gzjoint_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gzshare_replay import months, rebuild

LAST = "city-resale-alarmspan-20261216-v1.json"
SHA = "f5293cbbb0a23a35c4f9c179f47095c7bfbd1ff354611014e8fa1c25c5d92fca"


def decisions(g, dates, prices, need):
    shares, _ = rebuild(g, dates, prices, 0, False, months())
    moves = {}
    counts = Counter()
    active = {}
    last = {}
    for w in g["windows"]:
        t = w["origin"]
        if t[:7] < "2013-05":
            continue
        end = max(i for i, d in dates.items() if d <= w["issued_on"])
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            h = int(f["A"] > 0) - int(f["A"] < 0)
            alerts = {
                a: h if f[b] * f["A"] < 0 else 0
                for a, b in zip("PBC", "JLN", strict=True)
            }
            alerts["D"] = int(
                k == "广州" and "P" in shares.get(t, {}).get("actions", "")
            )
            details = {}
            for arm, x in alerts.items():
                key = k, arm
                prev = last.get(key)
                last[key] = x
                if x:
                    active.pop(key, None)
                    if need == 1 or prev == x:
                        active[key] = (t, x)
                        counts[arm] += 1
                elif key in active:
                    start, sign = active[key]
                    if dates[ix(start) + 1] <= w["issued_on"]:
                        del active[key]
                    elif h == -sign:
                        details[arm] = [start[:7], ix(t) - ix(start), sign]
            if details:
                moves.setdefault(t, {})[k] = {
                    "starts": details,
                    "actions": "".join(details),
                    "tick": prices[end][k],
                }
    return moves, dict(counts)


def split_check(z, moves, labels, g):
    def stats(r, seq):
        assert len(seq) == r["n"]
        assert sum(labels[t, k] * s > 0 for t, k, s in seq) == r["rescued"]
        assert sum(labels[t, k] * s < 0 for t, k, s in seq) == r["harmed"]
        assert r["net"] == r["rescued"] - r["harmed"]

    for tag, q in z["signal"].items():
        for arm in "PBCD":
            first = {}
            by_step = {
                str(j): {k: [] for k in ("for", "against", "flat", "all")}
                for j in (1, 2)
            }
            for t, v in moves.items():
                for k, r in v.items():
                    if k not in g["groups"][tag] or arm not in r["actions"]:
                        continue
                    m, j, s = r["starts"][arm]
                    first.setdefault((m, k), (t, k, s))
                    tick = (r["tick"] - 1000) * s
                    by_step[str(j)]["all"].append((t, k, s))
                    by_step[str(j)][
                        "for" if tick > 0 else "against" if tick < 0 else "flat"
                    ].append((t, k, s))
            stats(q[arm]["first"], list(first.values()))
            for step, bins in by_step.items():
                for key, seq in bins.items():
                    stats(q[arm][step][key], seq)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_expiry():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for need, target in [(2, z), (1, z["single"])]:
            moves, counts = decisions(g, dates, prices, need)
            assert target["rows"] == moves and target["starts"] == counts
            verify_stats(target, g, labels, moves)
            split_check(target, moves, labels, g)
            if need == 2:
                verify_loss(target, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
