"""Direct reconstruction of both old warnings and their incremental decisions."""

from collections import Counter, defaultdict
from itertools import combinations
from math import prod

import pytest

from tests.analysis.test_city_resale_alarmexit_replay import decisions, recreate
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_gtvstreak_replay import reconstruct
from tests.analysis.test_city_resale_streaktrace_replay import LAST as PARENT
from tests.analysis.test_city_resale_streaktrace_replay import SHA as PARENT_SHA

LAST = "city-resale-streaklease-20261216-v1.json"
SHA = "3174c74489881ef0c9fcbc39863a64d1d3911e545f6e0076ee5b863885956243"


def controls(batches, r):
    assert sum(map(len, batches.values())) == r["pool"]
    choices = 0
    dist = Counter({0: 1})
    for entries in batches.values():
        n = sum(chosen for _, chosen in entries)
        choices += int(0 < n < len(entries))
        next_dist = Counter()
        for subset in combinations(entries, n):
            x = sum(net for net, _ in subset)
            for net, count in dist.items():
                next_dist[x + net] += count
        dist = next_dist
    assert choices == r["alternatives"]
    assert sorted([v, n] for v, n in dist.items()) == r["distribution"]


def check_extras(rows, months, prices, summary):
    assert len(rows) == summary["n"]
    assert sum(r[2] for r in rows) == summary["net"]
    assert sum(r[2] for r in rows if r[0][:4] != "2019") == summary["outside_2019"]
    assert (
        min(
            sum(r[2] for r in rows if r[0] not in months[i : i + 6])
            for i in range(len(months) - 5)
        )
        == summary["drop_six"]
    )
    previous = {}
    spaced = adverse = 0
    loss = 0
    for t, k, net, f, y in sorted(rows):
        if ix(t) - previous.get(k, 0) >= 6:
            previous[k] = ix(t)
            spaced += net
        loss += abs(y + f / 2) - abs(y - f)
        ticks = [prices[ix(t) + i][k] for i in range(1, 7)]
        adverse -= sign(f) * sign(prod(2 * v + sign(f) for v in ticks) - 2000**6)
    assert (spaced, adverse) == (summary["spaced"], summary["adverse"])
    assert loss == pytest.approx(summary["delta"], abs=1e-8)


def compare(g, dates, prices, z, labels, wave, pairs):
    old, _ = decisions(g, dates, prices, 2)
    alarms = recreate(g, dates, prices, old, "B")
    streak = reconstruct(g, dates, prices)
    moves = {}
    batches = defaultdict(lambda: defaultdict(list))
    extras = defaultdict(list)
    for i, w in enumerate(g["windows"][20:], 20):
        t = w["origin"]
        prev = g["windows"][i - 1]
        for k, c in w["cities"].items():
            group = next(key for key in z["signal"] if k in g["groups"][key])
            f = c["forecast_pct"]
            b = prev["cities"][k]["forecast_pct"]
            alarm = "P" in alarms.get(t, {}).get(k, {}).get("actions", "")
            active = "P" in streak.get(t, {}).get(k, {}).get("actions", "")
            flip = b["A"] * f["A"] < 0 and b["L"] * b["A"] < 0 and f["L"] * f["A"] > 0
            conflict = f["A"] * f["N"] < 0
            net = -sign(f["A"] * labels[t, k])
            if flip and not alarm:
                batches[group][t, sign(f["A"])].append((net, active))
            if not alarm and not (active and (flip or conflict)):
                continue
            flags = (
                "PBCD"
                if alarm
                else ("P" if flip else "") + ("C" if conflict else "") + "D"
            )
            row = {"actions": flags, "month": w["reference_month"]}
            if flip and active:
                source = wave[i - 1]["cities"][k]
                assert "A" in source["flags"] and source["forecast_pct"]["P"] == b["A"]
                prior = g["windows"][i - 2]["cities"][k]["forecast_pct"]
                row.update(
                    source="annual",
                    repeat=prior["A"] * b["A"] > 0 and prior["L"] * prior["A"] < 0,
                )
            moves.setdefault(t, {})[k] = row
            if not alarm:
                for a in flags:
                    extras[group, a].append((t, k, net, f["A"], labels[t, k]))
                    pairs[group, a][w["reference_month"], k].append(
                        [w["issued_on"], net]
                    )
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for group, r in z["signal"].items():
        controls(batches[group], r["controls"])
        months = [w["origin"] for w in g["windows"][0 if group == "primary" else 19 :]]
        for a in "PCD":
            check_extras(extras[group, a], months, prices, r["added"][a])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_streaklease():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    name = "city-resale-loadwave-20261215-v1.json"
    wave = load(name, doc["inputs"][name])["publication_proxy"]
    pairs = defaultdict(lambda: defaultdict(list))
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        compare(
            g,
            dates,
            prices,
            doc["publication_proxy"][stage],
            labels,
            wave[stage]["windows"],
            pairs,
        )
    for group, r in doc["first"].items():
        for arm, result in r.items():
            items = pairs[group, arm]
            assert len(items) == result["n"]
            assert sum(min(v)[1] for v in items.values()) == result["net"]
            assert result["repeated"] == sorted(
                [t, k, sorted(v)] for (t, k), v in items.items() if len(v) > 1
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
