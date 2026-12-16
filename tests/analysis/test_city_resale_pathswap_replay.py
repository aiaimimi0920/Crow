"""Independent forward reconstruction: settle previous pairs only at the data cutoff."""

from collections import Counter, defaultdict
from itertools import permutations
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathcross_replay import LAST as CROSS
from tests.analysis.test_city_resale_pathcross_replay import SHA as CROSS_SHA
from tests.analysis.test_city_resale_pathlocal_replay import LAST as LOCAL

LAST = "city-resale-pathswap-20261216-v1.json"
SHA = "ad7759723fa3d936aaff5b4a0192d1b271ebf717bd436c4835a03f1276da9edb"


def ballots(editions, pools, calls, labels, dates, clocks, excluded):
    past = defaultdict(list)
    ledger = {}
    for t, batch in sorted(editions.items()):
        if t[:7] in excluded:
            continue
        for src in {"gj", "close"}.intersection(batch):
            _, v, changes = batch[src]
            month, issue = clocks[t]
            for pool in pools:
                now = {k for k in pool if k in changes and (t, k) in calls}
                city = defaultdict(list)
                for k, j in permutations(sorted(now), 2):
                    h = calls[t, k]
                    if calls[t, j] != h:
                        continue
                    key = (src, v, k, j, h)
                    matches = [
                        q
                        for q in past[key]
                        if ix(q) + 6 < month
                        and max(dates[ix(q) + i] for i in range(1, 7)) < issue
                        and sign(labels[q, k]) * sign(labels[q, j]) == -1
                    ]
                    past[key].append(t)
                    if not matches:
                        continue
                    q = max(matches)
                    old = editions[q][src][2]
                    diff = changes[k] - changes[j]
                    gap = old[k] - old[j]
                    tests = {
                        "P": sign(diff) == sign(changes[k]) == h and sign(gap) == -h,
                        "B": sign(diff) == h,
                        "C": sign(diff - gap) == h,
                        "D": sign(diff) == sign(changes[k]) == -h and sign(gap) == h,
                    }
                    flags = "".join(
                        a for a, yes in tests.items() if yes and sign(labels[q, k]) == h
                    )
                    city[k].append([j, q, flags])
                for k, rows in city.items():
                    flags = Counter(a for _, _, f in rows for a in f)
                    actions = "".join(a for a in "PBCD" if flags[a] > len(rows) // 2)
                    ledger.setdefault(t, {})[k] = {
                        "source": src,
                        "actions": actions,
                        "ballots": sorted(rows),
                    }
    return ledger


def verify_stats(z, g, labels, moves):
    totals = defaultdict(list)
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        m = ix(t)
        outside = not any(
            j // 12 in (2014, 2018, 2021) or ix("2023-05") <= j <= ix("2023-08")
            for j in range(m - 5, m + 6)
        )
        for k, c in w["cities"].items():
            f = c["forecast_pct"]["A"]
            y = labels[t, k]
            actions = moves.get(t, {}).get(k, {}).get("actions", "")
            for name, ids in g["groups"].items():
                if k not in ids or (i < 19 and name != "primary"):
                    continue
                for a in "APBCD":
                    u = -f / 2 if a in actions else f
                    for part, use in [
                        ("all", True),
                        ("recent", i >= 105),
                        ("outside", outside),
                    ]:
                        if use:
                            totals[name, part, a].append(
                                (sign(u) == sign(y), sign(u) != 0, abs(y - u))
                            )
    for (name, part, a), rows in totals.items():
        ref = z["audit" if part == "outside" else "results"][name][part]
        scores = ref["scores"][a]
        hit, n, err = zip(*rows, strict=True)
        assert (len(rows), sum(hit), sum(n)) == (
            ref["n"],
            scores["hits"],
            scores["directional_n"],
        )
        assert abs(fsum(err) / len(rows) - scores["mae_pp"]) < 1e-10


def verify_support(z, moves, calls, labels):
    for src, out in z["sources"].items():
        matches = [
            (t, k, r)
            for t, row in moves.items()
            for k, r in row.items()
            if r["source"] == src
        ]
        assert len(matches) == out["eligible"]
        for a in "PBCD":
            used = [(t, k, r) for t, k, r in matches if a in r["actions"]]
            delta = [-calls[t, k] * sign(labels[t, k]) for t, k, _ in used]
            supports = Counter(
                q for _, _, r in used for q in {p for _, p, v in r["ballots"] if a in v}
            )
            assert out["arms"][a] == {
                "n": len(used),
                "support": dict(supports),
                "saved": delta.count(1),
                "wrong": delta.count(-1),
                "net": sum(delta),
            }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_swap_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][CROSS] == CROSS_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    editions = read(CROSS)["editions"]
    dates, prices = tables(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    scored = read(LOCAL)["publication_proxy"]
    for stage, g in panel.items():
        calls = {}
        labels = {}
        clocks = {}
        pools = [g["groups"][v] for v in ("joint", "market16")]
        for w, r in zip(g["windows"], scored[stage]["forecasts"], strict=True):
            t = w["origin"]
            assert t == r["origin"]
            m = ix(t) - (2 if stage == "initial" else 1)
            assert m == ix(w["reference_month"])
            assert w["issued_on"] == (t if stage == "initial" else dates[m])
            clocks[t] = m, w["issued_on"]
            for k, c in w["cities"].items():
                if k in r["rows"]:
                    calls[t, k] = sign(c["forecast_pct"]["A"])
                labels[t, k] = (
                    prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
                ) / 10**16
        for name, excluded in [
            ("all", set()),
            ("no_january", {"2022-01"}),
            ("no_discovery", {"2022-01", "2022-09", "2022-10", "2022-11"}),
        ]:
            z = doc["publication_proxy"][stage]["runs"][name]
            moves = ballots(editions, pools, calls, labels, dates, clocks, excluded)
            assert moves == z["ballots"]
            verify_stats(z, g, labels, moves)
            verify_support(z, moves, calls, labels)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
