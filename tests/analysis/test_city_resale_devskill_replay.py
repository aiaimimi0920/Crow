from collections import defaultdict
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_devflow_replay import LAST as PARENT
from tests.analysis.test_city_resale_devflow_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_devflow_replay import features, source
from tests.analysis.test_city_resale_devgap_replay import expected
from tests.analysis.test_city_resale_devquote_replay import (
    data,
    verify_metrics,
    verify_pairs,
)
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

LAST = "city-resale-devskill-20261216-v1.json"
SHA = "bf0c42b879c3272f7737e4366cf1fdb693b1e87967a535a60af7de865eab6231"


KEYS = ("primary", "other48", "market16")


def separated(result, rows):
    end = 0
    groups = []
    keep = []
    for t, n, scores in rows:
        if not keep or ix(t) >= ix(keep[-1][0]) + 6:
            keep.append((t, scores))
        if ix(t) + 1 > end:
            groups.append([ix(t) + 1, ix(t) + 6])
        else:
            groups[-1][1] = ix(t) + 6
        end = ix(t) + 6
    assert groups == [[ix(d + "-01") for d in pair] for pair in result["episodes"]]
    assert result["months"] == [t for t, _ in keep]
    assert result["accuracy"] == pytest.approx(
        [mean(v[i] for t, v in keep) for i in range(4)]
    )


def opportunity(q, rows):
    by = defaultdict(list)
    for r in rows:
        by[r["origin"]].append(r)
    for name, v in q.items():
        months = {}
        for t, batch in by.items():
            vals = [r["net"] for r in batch]
            if name == "all" or (name == "mixed") == (min(vals) < 0 < max(vals)):
                months[t] = max(vals)
        assert (v["n"], v["required"], v["optional"]) == (
            len(months),
            sum(months.values()),
            sum(x == 1 for x in months.values()),
        )
        for a in "PBC":
            chosen = [r for r in rows if r["origin"] in months and a in r["history"]]
            assert v[a] == {
                "n": len(chosen),
                "up": sum(r["net"] == 1 for r in chosen),
                "net": sum(r["net"] for r in chosen),
                "ready": sum(len(r["history"][a]) > 2 for r in chosen),
                "approved": sum(a in r["actions"] for r in chosen),
            }


def trained(winners, t, k, issued, m, exclude, dates, truth):
    keep = []
    for u, j in winners:
        if u >= t or j in exclude or j == k or ix(u) + 6 >= m:
            continue
        if keep and ix(u) - ix(keep[-1][0]) < 6:
            continue
        if max(dates[ix(u) + a] for a in range(1, 7)) >= issued:
            continue
        keep.append([u, j, dates[ix(u) + 6], sign(truth[u, j])])
    return keep


def reconstruct(s, g, fs, prices, dates, days, src, bars, truth):
    records = expected(g, s, fs, prices, dates, days, src)
    eligible = defaultdict(list)
    for (t, k), v in records.items():
        if v[0] == "repeat" and v[4] is not None:
            eligible[t].append(k)
    calls = defaultdict(list)
    result = {}
    for i, w in enumerate(g["windows"][20:], 20):
        t = w["origin"]
        pool = eligible[t]
        if len(pool) < 3:
            continue
        lo = g["windows"][i - 1]["issued_on"]
        hi = w["issued_on"]
        m = ix(t) - (2 if s == "initial" else 1)
        v = features(src, bars, [d for d in days if lo <= d < hi], pool)
        for k in pool:
            first = all(fs[s, t, k]["R"] > fs[s, t, j]["R"] for j in pool if j != k)
            low = all(v[k][1] < v[j][1] for j in pool if j != k)
            past = {}
            acts = set()
            for a, keep in [("P", first and low), ("B", first), ("C", low)]:
                if not keep:
                    continue
                samples = trained(
                    calls[a], t, k, hi, m, g["groups"]["primary"], dates, truth
                )
                past[a] = samples
                if (
                    len(samples) > 2
                    and sum(r[-1] == 1 for r in samples) > len(samples) // 2
                ):
                    acts.add(a)
                calls[a].append((t, k))
            if first and low:
                acts.add("D")
            result[t, k] = (past, acts, hi, m, float(v[k][1]))
    return result


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_devskill():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    parent = load(PARENT, PARENT_SHA)["publication_proxy"]
    days, src = data(doc)
    bars = source(doc)
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(list)
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        z = doc["publication_proxy"][s]
        separated(z["separated"], parent[s]["ranking"]["all"]["monthly"])
        want = reconstruct(s, g, fs, prices, dates, days, src, bars, truth)
        opportunity(z["opportunity"], [r for j in KEYS for r in z[j]["ledger"]])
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
                    r["history"],
                    set(r["actions"]),
                    r["issued"],
                    ix(r["month"] + "-01"),
                    r["score"][0],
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
