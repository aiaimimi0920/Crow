"""Second implementation: construct record breaks from monthly published ticks."""

from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats
from tests.analysis.test_city_resale_quotaprint_replay import LAST as PARENT
from tests.analysis.test_city_resale_quotaprint_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_quotaprint_replay import middle

LAST = "city-resale-quotatail-20261216-v1.json"
SHA = "9773b21cb741e548b23c593539de80554e5f33c15cd3706cc697f5a87b0b1287"


def reconstruct(g, s, dates, prices):
    moves, labels = {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert (
            ix(w["reference_month"])
            == m
            == max(j for j, v in dates.items() if v <= w["issued_on"])
        )
        assert w["issued_on"] == (t if s == "initial" else dates[m])
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
        if m - 12 < ix("2013-01"):
            continue
        months = range(m - 12, m + 1)
        assert max(dates[j] for j in months) <= w["issued_on"]
        annual = {
            k: prod(prices[i][k] for i in range(m - 12, m)) - 10**36
            for k in w["cities"]
        }
        for peers in (g["groups"]["joint"], g["groups"]["market16"]):
            line = middle(abs(annual[k]) for k in peers)
            centers = [middle(prices[i][k] for k in peers) for i in months]
            for k in annual.keys() - set(peers):
                h = sign(w["cities"][k]["forecast_pct"]["A"])
                if h * annual[k] <= line:
                    continue
                x = [h * (prices[j][k] - 1000) for j in months]
                y = [
                    h * (prices[j][k] * 2 - c)
                    for j, c in zip(months, centers, strict=True)
                ]
                crossed = y[-2] > 0 > y[-1]
                worst = (
                    sorted(y).index(y[-1]) == 0 and y.count(y[-1]) == 1 and y[-1] < 0
                )
                raw = x[-2] > 0 > x[-1] and x.index(min(x)) == 12
                flags = (
                    ("P" if crossed and worst else "")
                    + ("B" if worst else "")
                    + ("C" if crossed else "")
                    + ("D" if raw else "")
                )
                moves.setdefault(t, {})[k] = {
                    "actions": flags,
                    "side": h,
                    "gap": y[-2:],
                    "floor": min(y[:12]),
                }
    return moves, labels


def check_subsets(g, z, prior, moves, labels):
    for t, batch in prior.items():
        assert z["policy_pair"][t] == {
            k: moves.get(t, {}).get(k, {}).get("actions") for k in batch
        }
    for group, record in z["signal"].items():
        buckets = {"up": [], "down": [], "apart": []}
        for w in g["windows"]:
            t = w["origin"]
            for k, q in moves.get(t, {}).items():
                if k not in g["groups"][group] or "P" not in q["actions"]:
                    continue
                f = w["cities"][k]["forecast_pct"]["A"]
                y = labels[t, k]
                change = (-sign(y) * sign(f), abs(y + f / 2) - abs(y - f))
                buckets["up" if f > 0 else "down"].append(change)
                if min(abs(ix(t) - ix(j)) for j in prior) >= 6:
                    buckets["apart"].append(change)
        for key, rows in buckets.items():
            assert record[key] == pytest.approx(
                {
                    "n": len(rows),
                    "net": sum(r[0] for r in rows),
                    "delta": fsum(r[1] for r in rows),
                },
                abs=1e-10,
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_quotatail_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(PARENT)["publication_proxy"]
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        moves, labels = reconstruct(g, s, dates, prices)
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        check_subsets(g, z, prior[s]["rows"], moves, labels)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
