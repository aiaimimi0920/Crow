"""Independent settlement, exhaustive cutoff search and matching certificates."""

from fractions import Fraction
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bankfade_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankfade_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-banklimit-20261216-v1.json"
SHA = "857abd04dda6bf9f281e73ff65f358ce6dde3fb85bdd40973a310baa27c1a78a"


def estimates(rows, arm):
    candidates = []
    for cut in {r[arm] for r in rows if r[arm]}:
        active = [r for r in rows if r[arm] >= cut]
        worst = min(
            sum(r["net"] for r in active if r["year"] != y)
            for y in {r["year"] for r in active}
        )
        if worst > 0 and fsum(r["err"] for r in active) <= 0:
            candidates.append((worst, sum(r["net"] for r in active), cut))
    return max(candidates)[2] if candidates else None


def verify_bound(proof, rows):
    for a in "PBCD":
        cuts = {v[a] for v in rows} | {27721}
        best = max(sum(v["gain"] for v in rows if v[a] >= c) for c in cuts)
        assert proof["single"][a] == {
            "max_net": best,
            "majority": sum(v["gain"] for v in rows if v[a] > 13860),
        }
    for names in ("PD", "PC"):
        q = proof["joint"][names]

        def order(i, j, names=names):
            return all(rows[i][a] <= rows[j][a] for a in names)

        pairs = q["pairs"]
        assert len({x for p in pairs for x in p}) == len(pairs) * 2
        for i, j in pairs:
            assert rows[i]["gain"] == 1 and rows[j]["gain"] == -1 and order(i, j)
        chosen = set(q["selected"])
        rest = set(range(len(rows))) - chosen
        assert not any(order(i, j) for i in chosen for j in rest)
        assert (
            q["max_net"]
            == sum(v["gain"] == 1 for v in rows) - len(pairs)
            == sum(rows[i]["gain"] for i in chosen)
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_cutoffs():
    doc = load(LAST, SHA)
    assert doc["unit"] == 27720 and doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        groups = ("primary", "other48", "market16")
        owner = {k: a for a in groups for k in g["groups"][a]}
        labels = {}
        rows = {}
        moves = {}
        models = {}
        for w in g["windows"]:
            t = w["origin"]
            ref = ix(t) - 1 - int(stage == "initial")
            for k in w["cities"]:
                labels[t, k] = (
                    prod(prices[ix(t) + d][k] for d in range(1, 7)) - 10**18
                ) / 10**16
            match = prior[stage]["match"][t]
            if not any(match.values()):
                continue
            models[t] = {}
            for name in groups:
                records = [
                    r
                    for (q, k), r in rows.items()
                    if owner[k] not in ("primary", name)
                    and ix(q) + 6 < ref
                    and r["published"] < w["issued_on"]
                ]
                models[t][name] = {
                    "n": len(records),
                    "cuts": {a: estimates(records, a) for a in "PBCD"},
                }
            for k, opps in match.items():
                if not opps:
                    continue
                votes = list(opps.values())
                counts = [
                    votes.count(["LH", False]),
                    sum(rank == "LH" for rank, _ in votes),
                    sum(not small for _, small in votes),
                    votes.count(["LH", True]),
                ]
                shares = [Fraction(n, len(votes)) * 27720 for n in counts]
                assert all(x.denominator == 1 for x in shares)
                s = dict(zip("PBCD", map(int, shares), strict=True))
                flags = "".join(
                    a
                    for a, threshold in models[t][owner[k]]["cuts"].items()
                    if threshold and s[a] >= threshold
                )
                moves.setdefault(t, {})[k] = {"points": s, "actions": flags}
                y = labels[t, k]
                f = w["cities"][k]["forecast_pct"]["A"]
                ticks = [prices[ix(t) + d][k] for d in range(1, 7)]
                rows[t, k] = {
                    **s,
                    "year": t[:4],
                    "net": -sign(y),
                    "err": abs(y + f / 2) - abs(y - f),
                    "published": max(dates[ix(t) + d] for d in range(1, 7)),
                    "adverse": -sign(prod(2 * v + 1 for v in ticks) - 2000**6),
                }
        assert moves == z["rows"] and models == z["models"]
        verify_stats(z, g, labels, moves)
        for group in groups:
            seq = [rows[r["origin"], r["city"]] for r in z["audit"][group]["ledger"]]
            assert len(seq) == sum(owner[k] == group for _, k in rows)
            for tag in ("net", "adverse"):
                verify_bound(
                    z["signal"][group]["ceiling"][tag],
                    [{**r, "gain": r[tag]} for r in seq],
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
