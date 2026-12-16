from collections import defaultdict
from math import prod

import pytest

from tests.analysis.test_city_resale_devflow_replay import features, source
from tests.analysis.test_city_resale_devgap_replay import expected
from tests.analysis.test_city_resale_devquote_replay import (
    data,
    rebuild,
    verify_metrics,
    verify_pairs,
)
from tests.analysis.test_city_resale_devskill_replay import LAST as PARENT
from tests.analysis.test_city_resale_devskill_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-devpulse-20261216-v1.json"
SHA = "301aac7d02a027170abdb24fe063abb432e8418ded4c4bc9d40fade902728b8b"


KEYS = ("primary", "other48", "market16")


def breadth(history, now, exclude):
    keys = sorted(k for k in now if k in history and k != exclude)
    votes = [[sum(v[k][j] > 0 for k in keys) for v in (history, now)] for j in range(3)]
    acts = set()
    n = len(keys)
    if n >= 5:
        for a, (p, q) in zip("PCD", votes, strict=True):
            if q >= 2 * n / 3:
                if a == "P":
                    acts.add("B")
                if p <= n / 2:
                    acts.add(a)
    return keys, votes, acts


def totals(rows):
    best = [r["best"] for r in rows]
    return [
        len(rows),
        best.count(1),
        best.count(-1),
        sum(r["net"] for r in rows),
        sum(best),
    ]


def compare(result, rows):
    assert result["all"] == totals(rows)
    assert result["rows"] == rows
    for a in ("pulse", "same", "lagged"):
        off = [r for r in rows if not r[a]]
        on = [r for r in rows if r[a]]
        spaced = []
        for r in on:
            if not spaced or ix(r["origin"]) - ix(spaced[-1]["origin"]) >= 6:
                spaced.append(r)
        assert result[a] == {
            "on": totals(on),
            "off": totals(off),
            "spaced": totals(spaced),
        }


def reconstruct(g, s, fs, days, src, bars, truth, records):
    bases = defaultdict(list)
    for (t, k), v in records.items():
        if v[0] == "repeat":
            bases[t].append(k)
    chosen = {}
    previous = {}
    last = False
    table = defaultdict(list)
    for i, w in enumerate(g["windows"][20:], 20):
        t = w["origin"]
        q = rebuild(days, src, g["windows"][i - 1]["issued_on"], w["issued_on"])
        b = features(src, bars, q["sessions"], q["votes"])
        now = {k: [v[0], v[1], q["votes"][k][0]] for k, v in b.items()}
        same = "P" in breadth(previous, now, None)[2]
        for key in (*KEYS, "quoted"):
            relevant = now if key == "quoted" else g["groups"][key]
            pool = sorted(k for k in bases[t] if k in relevant)
            if len(pool) < 3:
                continue
            ranked = sorted(pool, key=lambda k: -fs[s, t, k]["R"])
            k = (
                ranked[0]
                if fs[s, t, ranked[0]]["R"] != fs[s, t, ranked[1]]["R"]
                else None
            )
            keys, votes, acts = breadth(previous, now, k)
            if key != "quoted" and k:
                chosen[t, k] = (keys, votes, acts, w["issued_on"], w["reference_month"])
            table[key].append(
                {
                    "origin": t,
                    "city": k,
                    "keys": pool,
                    "pulse": bool(k and "P" in acts),
                    "same": same,
                    "lagged": last,
                    "best": max(sign(truth[t, j]) for j in pool),
                    "net": sign(truth[t, k]) if k else 0,
                }
            )
        previous = now
        last = same
    return chosen, table


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_devpulse():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    days, src = data(doc)
    bars = source(doc)
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        records = expected(g, s, fs, prices, dates, days, src)
        want, table = reconstruct(g, s, fs, days, src, bars, truth, records)
        for name in (*KEYS, "quoted"):
            compare(z["timing"][name], table[name])
        for group in KEYS:
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            q = z[group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert rows.keys() == {(t, k) for t, k in want if k in keys} and len(
                rows
            ) == len(q["ledger"])
            for (t, k), r in rows.items():
                assert (
                    r["score"],
                    r["counts"],
                    set(r["actions"]),
                    r["issued"],
                    r["month"],
                ) == want[t, k]
                assert r["stage"] == s and r["net"] == sign(truth[t, k])
                d = (
                    prod(2 * prices[j][k] - 1 for j in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                assert r["adverse"] == (d > 0) - (d < 0)
            verify_metrics(q, s, seq, keys, rows, fs, truth)
            groups[group].extend(rows.values())
    verify_pairs(groups, doc["publication_proxy"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
