"""Independent annual matching, integer distances, maturity, Brier and settlement."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import permutations
from math import prod
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_bankswing_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankswing_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_citybank_replay import LAST as BANK
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankfork-20261216-v1.json"
SHA = "fcb5e8bfe2dccd737004ba0ba12a696315443fc3f1b11f1f2f3c3a98275a0555"
UNIT = 10**19


def analogy(h, months, distance, labels):
    candidates = []
    if len(months) < 36:
        return None
    for t, pool in months.items():
        group = pool[h]
        if len(group) < 2:
            continue
        x, y = distance[t]
        best = None
        matches = []
        for i, j in permutations(group, 2):
            cost = x[i] + y[j]
            if best is None or best > cost:
                best = cost
                matches = []
            if best == cost:
                matches.append((i, j))
        candidates.append((best, -ix(t), t, matches, group))
    if len(candidates) < 12:
        return None
    result = []
    chosen = []
    for _, _, t, matched, group in sorted(candidates)[:12]:
        chosen.append([t, len(matched)])
        z = {i: sign(labels[t, i]) for i in group}
        n = len(group)
        sides = Counter(z.values())
        result.append(
            [
                Fraction(
                    sum(z[i] != z[j] and z[i] * z[j] != 0 for i, j in matched),
                    len(matched),
                ),
                Fraction(sum(z[i] == -h for i, j in matched), len(matched)),
                Fraction(sum(z[j] == -h for i, j in matched), len(matched)),
                Fraction(sides[1] * sides[-1] * 2, n * (n - 1)),
            ]
        )
    return {
        "selected": chosen,
        **{
            k: str(mean(v))
            for k, v in zip("qlrb", zip(*result, strict=True), strict=True)
        },
    }


def audit(q, book, tag):
    seq = []
    total = {"scored": Counter(), "alert": Counter()}
    for t, rows in book.items():
        if tag != "all" and t < "2022-01":
            continue
        costs = []
        for i, j, h, x, y, a, b, v in rows:
            if tag == "others" and "北京" in (i, j):
                continue
            split = x * y < 0
            p, base = map(Fraction, [v["q"], v["b"]])
            costs.append([float((e - split) ** 2) for e in (p, base, 0)])
            for key, counts in total.items():
                if key == "alert" and p <= 0.5:
                    continue
                counts["n"] += 1
                counts["ceiling"] += -min(h * x, h * y)
                if split:
                    counts["split"] += 1
                    counts["bank"] += int(x == 1)
                    for name, l, r in [
                        ("price", -abs(a), -abs(b)),
                        ("risk", Fraction(v["l"]), Fraction(v["r"])),
                    ]:
                        if l == r:
                            counts[name + "_ties"] += 1
                        elif (x if l > r else y) != h:
                            counts[name] += 1
                else:
                    counts["flat" if not x * y else "right" if x == h else "wrong"] += 1
        seq.append(np.mean(costs, axis=0) if costs else [np.nan] * 3)
    for k, c in total.items():
        assert c == Counter(q[k])
    m = np.array(seq)
    m[:, 1:] -= m[:, 0, None]
    n = len(m)
    rng = np.random.default_rng(20261216)
    starts = rng.integers(n, size=(4000, -(-n // 12)))
    idx = np.hstack([s[:, None] + range(12) for s in starts.T])[:, :n] % n
    ok = np.isfinite(m[idx, 0]).any(axis=1)
    v = q["brier"]
    assert (
        v["n"] == n
        and v["months"] == np.isfinite(m[:, 0]).sum()
        and v["empty"] == sum(~ok)
    )
    assert np.allclose(v["mean"], np.nanmean(m, axis=0))
    assert np.allclose(
        v["ci"], np.percentile(np.nanmean(m[idx[ok]], axis=1), [2.5, 97.5], axis=0)
    )


def check(g, z, quotes, dates, prices, lag):
    features, labels, seen, book, moves, donors = {}, {}, {}, {}, {}, {}
    training = set(g["groups"]["donors"]) - {"兰州"}
    assert len(training) == 35
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, v in dates.items() if v <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        quote = quotes[t]
        if quote:
            assert quote["last"] < w["issued_on"] and not training.intersection(
                quote["votes"]
            )
        now = seen[ix(t)] = (
            {k: sum(v[1]) for k, v in quote["votes"].items()} if quote else {}
        )
        prev = seen.get(ix(t) - 12, {})
        calls = {}
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            a = calls[k] = r["forecast_pct"]["A"]
            scaled = abs(Fraction(str(a))) * UNIT
            assert scaled.denominator == 1
            last = [prices[j][k] - 1000 for j in range(m - 2, m + 1)]
            features[t, k] = (
                int(scaled),
                sign(a) * sum(last) * (UNIT // 5),
                sign(a) * last[-1] * 3 * (UNIT // 5),
            )
        if t >= "2013-05":
            donors[t] = {
                h: [k for k in training if sign(calls[k]) == h] for h in (-1, 1)
            }
        matured = [
            u
            for u in donors
            if ix(u) + 6 < m
            and all(dates[j] < w["issued_on"] for j in range(ix(u) + 1, ix(u) + 7))
        ][-36:]
        months = {u: donors[u] for u in matured}
        last, pair_list = z["pairs"][t]
        assert last == (matured[-1] if matured else None)
        forecast = {(i, j): v for i, j, v in pair_list}
        assert len(forecast) == len(pair_list)
        available = now.keys() & prev.keys() & calls.keys()
        dist = {}
        for k in available:
            a, b, c = features[t, k]
            for u, group in months.items():
                dist[k, u] = {}
                for d in group.get(sign(calls[k]), []):
                    x, y, r = features[u, d]
                    dist[k, u][d] = abs(x - a) + abs(y - b) + abs(r - c)
        votes = defaultdict(list)
        book[t] = []
        for i, j in permutations(available, 2):
            h = sign(calls[i])
            if not h or sign(calls[j]) != h or now[i] <= now[j] or prev[i] >= prev[j]:
                continue
            q = analogy(
                h, months, {u: (dist[i, u], dist[j, u]) for u in months}, labels
            )
            assert q == forecast.pop((i, j))
            if not q:
                continue
            book[t].append(
                (i, j, h, sign(labels[t, i]), sign(labels[t, j]), calls[i], calls[j], q)
            )
            split = Fraction(q["q"]) > 0.5
            l, r = Fraction(q["l"]), Fraction(q["r"])
            for k, other, risk, opp in [(i, j, l, r), (j, i, r, l)]:
                votes[k].append(
                    [
                        split and ((k == i) == (h < 0)),
                        split and abs(calls[k]) < abs(calls[other]),
                        split and risk > opp,
                        risk > 0.5,
                    ]
                )
        assert not forecast
        for k, items in votes.items():
            actions = "".join(
                a
                for a, s in zip("PBCD", zip(*items, strict=True), strict=True)
                if mean(s) > 0.5
            )
            moves.setdefault(t, {})[k] = {"n": len(items), "actions": actions}
    assert z["rows"] == moves
    verify_stats(z, g, labels, moves)
    for tag, q in z["split"].items():
        audit(q, book, tag)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bankfork():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(BANK)["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(
            base[s], doc["publication_proxy"][s], prior[s]["quotes"], dates, prices, lag
        )
