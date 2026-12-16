"""Direct prefix products and city sets, separate from the rolling implementation."""

from collections import Counter
from math import prod

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_gtvlocal_replay import LAST as PARENT
from tests.analysis.test_city_resale_gtvlocal_replay import SHA as PARENT_SHA

LAST = "city-resale-gtvstreak-20261216-v1.json"
SHA = "271537e35ddb1e3dc359fbbec8789cfeccc5c31d6f343e090a0e87b9586a83fa"


def triggers(g, w, dates, prices, length, margin):
    m = ix(w["reference_month"])
    assert m == max(i for i, d in dates.items() if d <= w["issued_on"])
    if any(i not in prices for i in range(m - length, m)):
        return set()
    full = set.intersection(*(set(prices[i]) for i in range(m - length, m)))

    def holds(k, i, j, s):
        return (
            s
            * (
                prod(prices[r][k] * 2 - s * margin for r in range(i, j))
                - 2000 ** (j - i)
            )
            > 0
        )

    out = set()
    for s in (-1, 1):
        persistent = {
            k
            for k in full
            if all(holds(k, i, i + 3, s) for i in range(m - length, m - 2))
        }
        for name in ("market16", "other48"):
            peers = set(g["groups"][name])
            if not peers <= full or len(persistent & peers) <= len(peers) // 2:
                continue
            for k, c in w["cities"].items():
                if (k in g["groups"]["other48"]) != (name == "market16"):
                    continue
                if k not in full or c["forecast_pct"]["A"] * s <= 0:
                    continue
                if all(
                    holds(k, j, j + 3, -s) for j in range(m - length, m - 2)
                ) and holds(k, m - length, m + 1, -s):
                    out.add(k)
    return out


def reconstruct(g, dates, prices):
    result = {}
    old = {}
    for w in g["windows"]:

        def pool(n, b, issue=w):
            return triggers(g, issue, dates, prices, n, b)

        now = {k: sign(c["forecast_pct"]["A"]) for k, c in w["cities"].items()}
        switch = {k for k, h in now.items() if h * old.get(k, 0) < 0}
        b = pool(5, 0)
        by_arm = [b & switch, b, pool(5, 1) & switch, pool(3, 0) & switch]
        rows = {}
        for k in set.union(*by_arm):
            rows[k] = {
                "actions": "".join(
                    a for a, r in zip("PBCD", by_arm, strict=True) if k in r
                )
            }
        if rows:
            result[w["origin"]] = rows
        old = now
    return result


def total(rows):
    return [len(rows), sum(rows.values())]


def verify_overlap(g, z, prior, labels, first):
    for group, record in z["signal"].items():
        seq = g["windows"][0 if group == "primary" else 19 :]
        months = [w["origin"] for w in seq]
        by_arm = {a: {} for a in "PBCD"}
        for w in seq:
            t = w["origin"]
            for k, info in z["rows"].get(t, {}).items():
                if k not in g["groups"][group]:
                    continue
                net = -sign(w["cities"][k]["forecast_pct"]["A"] * labels[t, k])
                for a in info["actions"]:
                    by_arm[a][t, k] = net
                    first.setdefault((group, a, k, w["reference_month"]), []).append(
                        (w["issued_on"], net)
                    )
        stats = record["overlap"]
        for a, pairs in by_arm.items():
            assert stats[a]["outside_bj"] == total(
                {p: v for p, v in pairs.items() if p[1] != "北京"}
            )
            assert stats[a]["outside_2022"] == total(
                {p: v for p, v in pairs.items() if p[0][:4] != "2022"}
            )
            assert stats[a]["drop_six"] == min(
                sum(v for (t, k), v in pairs.items() if t not in months[i : i + 6])
                for i in range(len(seq) - 5)
            )
        old = {
            (r["origin"], r["city"]): r["net"]
            for r in prior["audit"][group]["ledger"]
            if "P" in r["actions"]
        }
        new = by_arm["P"]
        assert stats["common"] == total({p: new[p] for p in new if p in old})
        assert stats["only_new"] == total({p: new[p] for p in new if p not in old})
        assert stats["only_old"] == total({p: old[p] for p in old if p not in new})


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_gtvstreak():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    name = "city-resale-dissentexit-20261216-v1.json"
    old = load(name, doc["inputs"][name])["publication_proxy"]
    first = {}
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        moves = reconstruct(g, dates, prices)
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        verify_overlap(g, z, old[stage], labels, first)
    for group, summary in doc["earliest"].items():
        for arm, value in summary.items():
            assert value == total(
                {p: min(rows)[1] for p, rows in first.items() if p[:2] == (group, arm)}
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_same_price_month_attribution():
    """Only for explanation: the next initial call is unavailable at revision."""
    doc = load(LAST, SHA)
    panel, dates, prices = context(doc)
    pairs = {}
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        moves = doc["publication_proxy"][stage]["rows"]
        for old, w in zip(g["windows"][19:-1], g["windows"][20:], strict=True):
            t = w["origin"]
            for k in g["groups"]["other48"]:
                h = w["cities"][k]["forecast_sign"]["A"]
                previous = old["cities"][k]["forecast_sign"]["A"]
                action = "P" in moves.get(t, {}).get(k, {}).get("actions", "")
                net = -h * sign(labels[t, k]) if action else None
                pairs.setdefault((k, w["reference_month"]), {})[stage] = (
                    previous,
                    h,
                    net,
                    ix(t),
                )
    both, single = Counter(), Counter()
    for versions in pairs.values():
        if not any(row[2] is not None for row in versions.values()):
            continue
        a, b = versions["initial"], versions["revision"]
        assert a[3] == b[3] + 1
        if a[2] is not None and b[2] is not None:
            assert a[:2] == b[:2]
            both[a[2], b[2]] += 1
        else:
            assert a[:2] != b[:2]
            stage = "initial" if a[2] is not None else "revision"
            single[stage, versions[stage][2]] += 1
    assert both == {(1, 1): 26, (-1, -1): 33, (-1, 1): 6, (1, -1): 1}
    assert single == {
        ("initial", 1): 5,
        ("initial", -1): 12,
        ("revision", 1): 11,
        ("revision", -1): 11,
    }
