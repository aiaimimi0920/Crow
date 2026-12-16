"""Rebuild first eligible press windows and six published price intervals independently."""

from collections import defaultdict
from datetime import date, timedelta
from itertools import combinations, product
from math import prod

import pytest

from tests.analysis.test_city_resale_bjfunding_replay import LAST as PARENT
from tests.analysis.test_city_resale_bjfunding_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bjfunding_source import sources
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-fundbrake-20261216-v1.json"
SHA = "774f65d48fe8c0c92f493ec71b7a69e15c1f895722ac1d989751393262d5dd1e"
BJ = "北京"


def margin(ticks, h):
    left, right = (ticks[:3], ticks[3:]) if h > 0 else (ticks[3:], ticks[:3])
    return [
        8 * (prod(left) - prod(right)),
        prod(2 * x - 1 for x in left) - prod(2 * x + 1 for x in right),
    ]


def tally(seq):
    gains = [r for r, d in seq]
    return {
        "n": len(seq),
        "rescued": gains.count(1),
        "harmed": gains.count(-1),
        "net": sum(gains),
        "delta": sum(d for r, d in seq),
    }


def verify(z, prior, g, labels, dates, prices, lag):
    table = sources()
    news = sorted(
        (date.fromisoformat(r["published"]) + timedelta(days=lag), k, r["speed"][0])
        for k, r in table.items()
        if "speed" in r
    )
    prev = date.min
    moves = {}
    groups = g["groups"]
    pools = {
        "beijing": [BJ],
        "three": set(groups["primary"]) - {BJ},
        **{k: groups[k] for k in ("donors", "external", "market16")},
    }
    bins = {k: defaultdict(list) for k in pools}
    exclude = defaultdict(list)
    strata = defaultdict(lambda: defaultdict(list))
    for w in g["windows"]:
        t = w["origin"]
        now = date.fromisoformat(w["issued_on"])
        reports = [(k, v) for day, k, v in news if prev <= day < now]
        prev = now
        votes = {v for k, v in reports}
        s = votes.pop() if len(votes) == 1 else 0
        end = max(i for i, d in dates.items() if d <= str(now))
        data = {}
        for k, r in w["cities"].items():
            f = r["forecast_pct"]["A"]
            seq = [prices.get(i, {}).get(k) for i in range(end - 5, end + 1)]
            if not f or None in seq:
                continue
            assert end < ix(t) and all(
                dates[i] <= str(now) for i in range(end - 5, end + 1)
            )
            h = 1 if f > 0 else -1
            y = labels[t, k]
            delta = (int(f * y < 0) - int(f * y > 0), abs(y + f / 2) - abs(y - f))
            data[k] = (h, margin(seq, h), delta)
        flag = ""
        if s and BJ in data:
            sign, m, diff = data[BJ]
            if s != sign:
                flag = "PBC" if m[1] > 0 else "BD" if m[0] > 0 else "D"
            elif m[1] > 0:
                flag = "C"
            moves[t] = {
                BJ: {
                    "actions": flag,
                    "margin": m,
                    "reports": [k for k, v in reports],
                    "speed": s,
                }
            }
            for key, yr in (("all", None), ("same_year", t[:4])):
                strata[key][sign, yr, m[1] > 0].append(("P" in flag, diff[0]))
            if not t.startswith("2017"):
                for a in flag:
                    exclude[a].append(diff)
        old = prior["rows"].get(t, {}).get(BJ, {}).get("actions", "")
        assert int("P" in flag) + int("D" in flag) == int("P" in old)
        for tag, keys in pools.items():
            for k in keys:
                if k not in data:
                    continue
                h, (_, robust), delta = data[k]
                b = bins[tag]
                b["ready"].append(k)
                if robust > 0:
                    b["all"].append(delta)
                    if t in moves and h == data[BJ][0]:
                        b["same"].append(delta)
                        if "P" in flag:
                            b["actions"].append(delta)
    assert z["rows"] == moves
    for a in "PBCD":
        assert z["no_2017"][a] == pytest.approx(tally(exclude[a]), abs=1e-8)
    for tag, b in bins.items():
        ref = z["price_only"][tag]
        assert ref["ready"] == len(b["ready"])
        for k in ("all", "same", "actions"):
            assert ref[k] == pytest.approx(tally(b[k]), abs=1e-8)
    for key, parts in strata.items():
        options = []
        actual = 0
        for rows in parts.values():
            n = sum(on for on, r in rows)
            options.append([sum(c) for c in combinations([r for on, r in rows], n)])
            actual += sum(r for on, r in rows if on)
        dist = [sum(x) for x in product(*options)]
        assert z["comparison"][key] == {
            "variable": sum(len(c) > 1 for c in options),
            "total": len(dist),
            "expected": sum(dist) / len(dist),
            "at_least": sum(x >= actual for x in dist),
        }
    verify_stats(z, g, labels, moves)
    if not lag:
        verify_loss(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_conditioned_speed():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    parent = load(PARENT, PARENT_SHA)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        p = parent["publication_proxy"][stage]
        verify(z, p, g, labels, dates, prices, 0)
        verify(z["delay"], p["delay"], g, labels, dates, prices, 7)
    assert doc["post_hoc"] and not doc["independent_city_verified"]
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
