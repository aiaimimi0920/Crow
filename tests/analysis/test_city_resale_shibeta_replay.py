"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_gjshift_replay import ROOT, ix, load
from tests.analysis.test_city_resale_shibor_replay import LAST as PARENT
from tests.analysis.test_city_resale_shibor_replay import SHA as PARENT_SHA

LAST = "city-resale-shibeta-20261216-v1.json"
SHA = "a67b6394cf3677a8c2ab74a1d678240c8d0ce58e1ec1d808c1119f493712d0c4"

from functools import lru_cache
from itertools import combinations

from tests.analysis.test_city_resale_fanbrake_replay import check, context
from tests.analysis.test_city_resale_shibor_replay import daily


def product_diffs(xs, ys, drop):
    return sum(
        (xs[i] - xs[j]) * (ys[i] - ys[j])
        for i, j in combinations(range(len(xs)), 2)
        if drop not in (i, j)
    )


def stability(xs, ys):
    return [
        product_diffs(xs, ys, None),
        max(product_diffs(xs, ys, i) for i in range(len(xs))),
    ]


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_covariance():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    rates = daily(doc)
    prior = load(PARENT, PARENT_SHA)["publication_proxy"]

    @lru_cache
    def cost(month):
        days = [d for d in rates if ix(d) < month]
        if len(days) < 80:
            return None
        values = [rates[d][1] for d in days[-80:]]
        return sum(sorted(values[-20:])[9:11]) - sum(sorted(values[:20])[9:11])

    def rebuild(stage, g, dates, prices):
        result = {}
        for w in g["windows"]:
            t = w["origin"]
            m = ix(w["reference_month"])
            for k, rec in prior[stage]["rows"].get(t, {}).items():
                if "P" not in rec["actions"]:
                    continue
                q = result.setdefault(t, {})
                q[k] = {"actions": "", "missing": True}
                factors = [cost(j) for j in range(m - 36, m + 1, 3)]
                if None in factors or any(j not in dates for j in range(m - 36, m)):
                    continue
                assert all(dates[j] < w["issued_on"] for j in range(m - 36, m))
                pool = g["groups"][
                    "market16" if k in g["groups"]["market16"] else "joint"
                ]
                complete = [
                    c for c in pool if all(c in prices[j] for j in range(m - 36, m))
                ]
                if len(complete) < 9 or k not in complete:
                    continue
                raw = []
                delta = []
                for j in range(m - 36, m, 3):

                    def speed(c, j=j):
                        return prices[j][c] + prices[j + 1][c] + prices[j + 2][c]

                    peers = sorted(speed(c) for c in complete if c != k)
                    middle = peers[len(peers) // 2] + peers[(len(peers) - 1) // 2]
                    raw.append(speed(k))
                    delta.append(2 * speed(k) - middle)
                a = stability(factors[:12], delta)
                b = stability(factors[:12], raw)
                c = stability(factors[1:], delta)
                flags = "".join(
                    arm
                    for arm, value in zip(
                        "PBCD", [max(a), a[0], max(b), max(c)], strict=True
                    )
                    if value < 0
                )
                q[k] = {
                    "actions": flags,
                    "peers": len(complete) - 1,
                    "relative_cov": a,
                    "raw_cov": b,
                    "lag_cov": c,
                }
        return result

    check(doc, *context(doc), rebuild)
