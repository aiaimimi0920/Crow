"""Independent stage quotas, all selections and rolled-up removals."""

from collections import Counter
from fractions import Fraction
from itertools import permutations
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_bankfree_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankfree_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankphase-20261216-v1.json"
SHA = "868300aef3fde4f9bde4fe17995a65d366e53d03e6fc6d823af8ed4865e2b5f6"


def fit(history, groups, vectors, arm, now):
    width = 12 if arm in "PB" else 36
    length = 2 if arm in "PC" else 1
    selected = []
    for j in range(0, 36, width):
        options = []
        for u in history[j : j + width]:
            if len(groups[u]) < 2 or len(vectors[u]) < length:
                continue
            distance = sum(
                abs(l - r)
                for l, r in zip(vectors[u][:length], now[:length], strict=True)
            )
            options.append((distance, -ix(u), u))
        if len(options) < width // 3:
            return [], "short"
        selected.extend(u for _, _, u in sorted(options)[: width // 3])
    for j in range(length):
        diff = [vectors[u][j] - now[j] for u in selected]
        if max(diff) < 0 or min(diff) > 0:
            return selected, ["now", "lag"][j]
    return selected, "ok"


def stat(t, group, values, labels, h):
    sides = {k: sign(labels[t, k]) for k in group}
    n = len(group)
    split = [
        (i, j) for i, j in permutations(group, 2) if sides[i] == 1 and sides[j] == -1
    ]
    d = Fraction(sum(y == -h for y in sides.values()), n)
    den = n * (n - 1)
    coefs = [
        Fraction(sum(sign(values[t, i][a] - values[t, j][a]) for i, j in split), den)
        for a in range(2)
    ]
    return [d, *coefs, Fraction(), Fraction(len(split), den * 2)]


def check(g, z, prior, dates, prices, lag):
    donors = set(g["groups"]["donors"]) - {"兰州"}
    history = {h: {} for h in (-1, 1)}
    vectors = {h: {} for h in (-1, 1)}
    stats, labels, values, plans, moves = {}, {}, {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            values[t, k] = [
                prod(prices[j][k] for j in range(m - 2, m + 1)),
                r["forecast_pct"]["A"],
            ]
        if t < "2013-05":
            continue
        for h in (-1, 1):
            groups = history[h]
            groups[t] = [k for k in donors if sign(values[t, k][1]) == h]
            vectors[h][t] = [len(groups[t])] + [
                len(group) for u, group in groups.items() if ix(u) + 3 == ix(t)
            ]
            seq = [
                u
                for u in groups
                if ix(u) + 6 < m
                and max(dates[ix(u) + j] for j in range(1, 7)) < w["issued_on"]
            ][-36:]
            if len(seq) != 36 or len(groups[t]) < 2:
                continue
            batch = plans.setdefault(t, {}).setdefault(str(h), {})
            for arm in "PBCD":
                ids, status = fit(seq, groups, vectors[h], arm, vectors[h][t])
                plan = batch[arm] = {"selected": ids, "status": status}
                if status == "ok":
                    for u in ids:
                        if (u, h) not in stats:
                            stats[u, h] = stat(u, groups[u], values, labels, h)
                    plan["rates"] = [
                        str(mean(v))
                        for v in zip(*(stats[u, h] for u in ids), strict=True)
                    ]
            for k in w["cities"].keys() - donors:
                if sign(values[t, k][1]) != h:
                    continue
                rank = Fraction(
                    sum(sign(values[t, k][0] - values[t, j][0]) for j in groups[t]),
                    len(groups[t]),
                )
                result = {}
                for arm, q in batch.items():
                    result[arm] = q["status"]
                    if q["status"] == "ok":
                        d, e = map(Fraction, q["rates"][:2])
                        result[arm] = (
                            "act" if min(d, d - h * rank * e) > 0.5 else "risk"
                        )
                actions = "".join(a for a, s in result.items() if s == "act")
                moves.setdefault(t, {})[k] = {"actions": actions, "votes": result}
        assert {k for k, v in moves.get(t, {}).items() if "D" in v["actions"]} == {
            k for k, v in prior["rows"].get(t, {}).items() if "P" in v["actions"]
        }
    assert plans == z["plans"] and moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for name, q in z["signal"].items():
        for part, groups in q["flow"].items():
            totals = {}
            for t, rows in moves.items():
                if part == "2019" and not t.startswith("2019"):
                    continue
                if part == "outside" and ix("2018-08") <= ix(t) <= ix("2020-05"):
                    continue
                for k, r in rows.items():
                    if k not in g["groups"][name]:
                        continue
                    a = r["actions"]
                    if not set(a).intersection("PD"):
                        continue
                    key = (
                        "added"
                        if "D" not in a
                        else "removed"
                        if "P" not in a
                        else "kept"
                    )
                    c = totals.setdefault(key, Counter())
                    gain = -sign(labels[t, k]) * sign(values[t, k][1])
                    c.update(
                        n=1, net=gain, correct=int(gain > 0), mistake=int(gain < 0)
                    )
                    if key == "removed":
                        c[r["votes"]["P"]] += 1
            assert totals == groups


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bankphase():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(base[s], doc["publication_proxy"][s], prior[s], dates, prices, lag)
