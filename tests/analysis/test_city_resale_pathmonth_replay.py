"""Reproduce the calendar and donor controls with a second implementation."""

from collections import Counter, defaultdict
from fractions import Fraction as Q
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathrisk_replay import (
    GROUPS,
    fraction,
    history,
    prediction,
    verify_alert,
)

LAST = "city-resale-pathmonth-20261216-v1.json"
SHA = "299372b253e73d7f7d39a5f6cfeb40433561ed64bdf38abe37a68258e881405a"


def verify_pair(r, states, k, g, i, prices, end):
    a, b = (
        ("donors", "market16")
        if k in g["groups"]["market16"]
        else ("market16", "donors")
    )
    key = states[i][k]
    sequences = []
    for source in (a, b):
        data = {}
        for j in range(20, end + 1):
            batch = []
            t = ix(g["windows"][j]["origin"])
            for other in g["groups"][source]:
                if other == k or states[j].get(other) != key:
                    continue
                y = prod(prices[t + h][other] for h in range(1, 7)) - 10**18
                batch.append(key[0] * y < 0)
            if batch:
                data[j] = fraction(batch)
        sequences.append(data)
    x, y = sequences
    assert r["source"] == a and r["last"] == end
    for name, v in zip(("first", "other"), sequences, strict=True):
        assert r[name] == [[j, str(q)] for j, q in v.items()]

    def enough(q):
        return len(q) >= 6 and fraction(q) > Q(1, 2)

    flags = [enough(list(y.values())), end - max(x) < 12, True]
    for name in ("forward", "backward"):
        pool = set(x)
        keep = []
        while pool:
            j = min(pool) if name == "forward" else max(pool)
            keep.append(j)
            pool.difference_update(range(j - 5, j + 6))
        assert keep == r[name]
        flags[2] &= enough([x[i] for i in keep])
    flags.append(all(flags))
    expected = "".join(a for a, f in zip("PBCD", flags, strict=True) if f)
    assert expected == r["actions"]
    return expected


def verify_reuse(audit):
    for arm, z in audit["reuse"].items():
        clusters = defaultdict(lambda: defaultdict(list))
        for r in audit["ledger"]:
            if arm != "parent" and arm not in r["actions"]:
                continue
            key = r["source"], tuple(r["state"]), tuple(map(tuple, r["first"]))
            clusters[key][r["origin"]].append(r["net"])
        assert len(clusters) == z["unique"]
        if clusters:
            lead = [fraction(d[min(d)]) for d in clusters.values()]
            all_months = [
                fraction([v for group in d.values() for v in group])
                for d in clusters.values()
            ]
            assert z["first_equal"] == float(fraction(lead))
            assert z["all_equal"] == float(fraction(all_months))


def check(stage, panel, docs, prior, series):
    pair, month = docs
    dates, prices = series
    g = panel[stage]
    original, _ = history(panel, stage, dates, prices)
    models = [
        history(panel, stage, dates, prices, start=21, monthly=v) for v in (False, True)
    ]
    candidates = {
        (r["origin"], r["city"]): r
        for group in ("joint", "market16")
        for r in pair["audit"][group]["ledger"]
    }
    scores = defaultdict(list)
    alerts = defaultdict(lambda: defaultdict(list))
    hist = {k: Counter() for k in GROUPS}
    banned = {
        j + h
        for j in range(ix("2014-01"), ix("2023-08") + 1)
        if j // 12 in (2014, 2018, 2021) or j >= ix("2023-05")
        for h in range(1, 7)
    }
    for i, w in enumerate(g["windows"]):
        t, m = ix(w["origin"]), ix(w["reference_month"])
        end = i - 7 - (t - m)
        assert dates[m] < dates[m + 1] and dates[m - 1] < w["issued_on"]
        outputs = []
        for name, (features, banks) in zip(
            ("consecutive", "forecasts"), models, strict=True
        ):
            expected, cache = {}, {}
            for k, code in features[i].items():
                source = "market16" if k in g["groups"]["joint"] else "donors"
                if (source, code) not in cache:
                    cache[source, code] = prediction(banks[source], code, end)
                if cache[source, code]:
                    expected[k] = cache[source, code]
            assert month[name][i] == {
                "origin": w["origin"],
                "last": end if end >= 21 else None,
                "rows": expected,
            }
            outputs.append(expected)
        for k, c in w["cities"].items():
            earlier = prior["forecasts"][i]["rows"].get(k)
            a, b = (out.get(k) for out in outputs)
            pair_flags = ""
            if earlier and "P" in earlier[-1]:
                r = candidates.pop((w["origin"], k))
                pair_flags = verify_pair(r, original, k, g, i, prices, end)
            y = (prod(prices[t + h][k] for h in range(1, 7)) - 10**18) / 10**16
            f = c["forecast_pct"]["A"]
            n = sign(f)
            for group in GROUPS:
                if k not in g["groups"][group] or (group != "primary" and i < 19):
                    continue
                if a and a[1] and b and b[1]:
                    alerts[group][t, n].append(
                        (Q(b[0]), Q(b[1]), Q(a[1]), n * sign(y) < 0)
                    )
                if b and b[1] and Q(b[1]) > Q(1, 2):
                    hist[group][Q(b[1])] -= n * sign(y)
                for j, actions in enumerate((pair_flags, b[-1] if b else "")):
                    for arm in "PBCD":
                        value = -f / 2 if arm in actions else f
                        row = sign(value) == sign(y), bool(sign(value)), abs(value - y)
                        for tag, use in (
                            ("all", True),
                            ("recent", i >= 105),
                            ("outside", banned.isdisjoint(range(t + 1, t + 7))),
                        ):
                            if use:
                                scores[j, group, arm, tag].append(row)
    assert not candidates
    for (j, group, arm, tag), rows in scores.items():
        stats = docs[j]["audit" if tag == "outside" else "results"][group][tag]
        v = stats["scores"][arm]
        h, n, e = zip(*rows, strict=True)
        assert (len(rows), sum(h), sum(n)) == (
            stats["n"],
            v["hits"],
            v["directional_n"],
        )
        assert abs(fsum(e) / len(rows) - v["mae_pp"]) < 1e-10
    for group in GROUPS:
        verify_reuse(pair["audit"][group])
        for j, name in enumerate(("base", "monthly", "consecutive")):
            verify_alert(
                alerts[group], month["audit"][group]["comparison"]["scores"][name], j
            )
    return list(hist.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_calendar_and_donor_controls():
    last = load(LAST, SHA)

    def read(name):
        return load(name, last["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read("city-resale-pathrisk-20261216-v1.json")["publication_proxy"]
    pair = read("city-resale-pathpair-20261216-v1.json")
    series = tables(read)
    hist = []
    for stage in panel:
        docs = [d["publication_proxy"][stage] for d in (pair, last)]
        hist.extend(check(stage, panel, docs, prior[stage], series))
    levels = set().union(*hist)
    best = max(
        min(sum(x for p, x in b.items() if p >= q) for b in hist) for q in levels | {2}
    )
    assert last["ceiling"] == {"levels": len(levels), "best_min_net": best}
    p = pair["publication_proxy"]["revision"]
    a, b = [dict(r["first"]) for r in p["audit"]["primary"]["ledger"]]
    common = a.keys() & b.keys()
    assert p["overlap"] == {
        "intersection": len(common),
        "weight": str(sum(min(Q(1, len(a)), Q(1, len(b))) for _ in common)),
    }
    for doc in (last, pair):
        assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
        assert not any(
            v["windows"] for g in doc["retrieval"].values() for v in g.values()
        )
