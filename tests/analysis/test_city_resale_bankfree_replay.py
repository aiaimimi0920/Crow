"""Independent brute-force prevalence, ordered outcomes and support ledger."""

from collections import Counter
from fractions import Fraction
from itertools import permutations
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_bankjudge_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankjudge_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankfree-20261216-v1.json"
SHA = "e5e54204ccb0c8da96a4426a132e4ac3075b5abb66d93c73419004685199307c"


def support(q, seq, keys, prior, labels, moves, full):
    by_city = Counter()
    months = Counter()
    for part, batches in q["layers"].items():
        for key, z in batches.items():
            items = {
                k: []
                for k in ("eligible", "full", "scored", "inside", "direct", "both")
            }
            for w in seq:
                t = w["origin"]
                if (part == "late") != (t >= "2022-01"):
                    continue
                for k in keys:
                    h = w["cities"][k]["forecast_sign"]["A"]
                    if (
                        not h
                        or key != "all"
                        and (key == "matched") != (k in prior["rows"].get(t, {}))
                    ):
                        continue
                    v = moves.get(t, {}).get(k)
                    gain = -h * sign(labels[t, k])
                    act = bool(v and "P" in v["actions"])
                    if act and key == "all":
                        by_city[k] += gain
                        for j in range(1, 7):
                            months[ix(t) + j] += gain
                    for tag, yes in zip(
                        items,
                        (
                            True,
                            t in full,
                            v,
                            v and v["inside"],
                            v and v["inside"] and Fraction(v["d"]) > 0.5,
                            act,
                        ),
                        strict=True,
                    ):
                        if yes:
                            items[tag].append((gain, act))
            for stage, rows in items.items():
                assert Counter(z[stage]) == Counter(
                    n=len(rows),
                    possible=sum(a == 1 for a, _ in rows),
                    saved=rows.count((1, True)),
                    lost=rows.count((-1, True)),
                )
    total = sum(by_city.values())
    assert by_city == q["by_city"] and q["drop_city"] == total - max(
        [0, *by_city.values()]
    )
    assert q["drop_target"] == total - max([0, *months.values()])


def check(g, z, prior, dates, prices, lag):
    donors = set(g["groups"]["donors"]) - {"兰州"}
    history, labels, values, plans, moves, stats = {}, {}, {}, {}, {}, {}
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
        history[t] = {
            h: [k for k in donors if sign(values[t, k][1]) == h] for h in (-1, 1)
        }
        seq = [
            u
            for u in history
            if ix(u) + 6 < m
            and max(dates[ix(u) + j] for j in range(1, 7)) < w["issued_on"]
        ][-36:]
        if len(seq) != 36:
            continue
        plans[t] = {}
        for h in (-1, 1):
            peers = history[t][h]
            n = len(peers)
            eligible = [u for u in seq if len(history[u][h]) > 1]
            if len(eligible) < 12:
                continue
            chosen = sorted(
                eligible, key=lambda u: (abs(n - len(history[u][h])), -ix(u))
            )[:12]
            for u in chosen:
                if (u, h) in stats:
                    continue
                group = history[u][h]
                y = {k: sign(labels[u, k]) for k in group}
                a = b = count = 0
                for i, j in permutations(group, 2):
                    if y[i] == 1 and y[j] == -1:
                        count += 1
                        a += sign(values[u, i][0] - values[u, j][0])
                        b += sign(values[u, i][1] - values[u, j][1])
                den = len(group) * (len(group) - 1)
                stats[u, h] = [
                    Fraction(sum(x == -h for x in y.values()), len(group)),
                    Fraction(a, den),
                    Fraction(b, den),
                    Fraction(0),
                    Fraction(count, 2 * den),
                ]
            rates = [mean(v) for v in zip(*(stats[u, h] for u in chosen), strict=True)]
            support_counts = [len(history[u][h]) for u in chosen]
            inside = min(support_counts) <= n <= max(support_counts)
            plans[t][str(h)] = {
                "selected": chosen,
                "count": n,
                "inside": inside,
                "rates": list(map(str, rates)),
            }
            if n < 2:
                continue
            for k in w["cities"].keys() - donors:
                if sign(values[t, k][1]) != h:
                    continue
                rank = Fraction(
                    sum(sign(values[t, k][0] - values[t, j][0]) for j in peers), n
                )
                direct = rates[0]
                risk = direct - rank * h * rates[1]
                flags = [
                    inside and min(direct, risk) > 0.5,
                    min(direct, risk) > 0.5,
                    risk > 0.5,
                    direct > 0.5,
                ]
                action = "".join(a for a, f in zip("PBCD", flags, strict=True) if f)
                moves.setdefault(t, {})[k] = {
                    "actions": action,
                    "d": str(direct),
                    "p": str(risk),
                    "inside": inside,
                    "r": str(rank),
                }
    assert plans == z["plans"] and moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for name, q in z["signal"].items():
        keys = sorted(set(g["groups"][name]) - donors)
        assert keys == q["cities"]
        seq = g["windows"] if name == "primary" else g["windows"][19:]
        support(q, seq, keys, prior, labels, moves, plans)
        if name == "other48":
            for arm, v in q["subset"].items():
                losses = []
                hits = 0
                for w in seq:
                    t = w["origin"]
                    for k in keys:
                        a = values[t, k][1]
                        f = (
                            -a / 2
                            if arm in moves.get(t, {}).get(k, {}).get("actions", "")
                            else a
                        )
                        hits += sign(f) == sign(labels[t, k])
                        losses.append(abs(f - labels[t, k]))
                assert hits == v["hits"] and mean(losses) == pytest.approx(v["mae_pp"])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bankfree():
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
