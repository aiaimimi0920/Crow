"""Independent exact switch counts, dominance certificates and pair outcomes."""

from collections import Counter
from fractions import Fraction
from itertools import permutations
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_bankwithin_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankwithin_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_citybank_replay import LAST as BANK
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bankswing-20261216-v1.json"
SHA = "2ff7670affc875e4fdc3c9a4f14dbdd1a56eecff8a3e774b1c3b67d1d90e1598"


def certs(rows, proof):
    for tag, q in proof.items():
        subset = [
            r
            for r in rows
            if (tag == "all" or r["origin"] >= "2022-01")
            and max(Fraction(r[k]) for k in "RY") > 0
        ]
        assert len(subset) == q["n"]
        for fields in ("RY", "ry"):
            coords = [tuple(Fraction(r[k]) for k in fields) for r in subset]
            for split in ("single", "side"):

                def le(i, j, coords=coords, subset=subset, split=split):
                    if split == "side" and subset[i]["h"] != subset[j]["h"]:
                        return False
                    return all(
                        x <= y for x, y in zip(coords[i], coords[j], strict=True)
                    )

                item = q[fields][split]
                pairs = item["pairs"]
                assert len({i for p in pairs for i in p}) == len(pairs) * 2
                for i, j in pairs:
                    assert le(i, j) and subset[i]["net"] == 1 and subset[j]["net"] == -1
                chosen = set(item["selected"])
                assert not any(
                    le(i, j) for i in chosen for j in set(range(len(subset))) - chosen
                )
                assert (
                    item["max_net"]
                    == sum(subset[i]["net"] for i in chosen)
                    == sum(r["net"] == 1 for r in subset) - len(pairs)
                )
                if split == "single" and "cost" in q[fields]:
                    assert q[fields]["cost"] == {
                        r["origin"]: [
                            w["origin"]
                            for j, w in enumerate(subset)
                            if w["net"] == -1 and le(i, j)
                        ]
                        for i, r in enumerate(subset)
                        if r["net"] == 1
                    }


def check(g, z, quotes, dates, prices, lag):
    seen, labels, calls, moves = {}, {}, {}, {}
    months = z["decomposition"]["months"]
    annual = Counter()
    for w in g["windows"]:
        t = w["origin"]
        assert (
            ix(t) - lag
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        q = quotes[t]
        if q:
            assert q["last"] < w["issued_on"]
        current = seen[ix(t)] = (
            {k: sum(v[1]) for k, v in q["votes"].items()} if q else {}
        )
        prior = seen.get(ix(t) - 12, {})
        sides = {}
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            calls[t, k] = r["forecast_pct"]["A"]
            if sign(calls[t, k]) and k in prior and k in current:
                sides[k] = sign(calls[t, k])
        for i, h in sides.items():
            peers = [
                j
                for j in sides
                if sides[j] == h and current[i] != current[j] and prior[i] != prior[j]
            ]
            if not peers:
                continue

            def opp(v, i=i, h=h, peers=peers):
                return {j for j in peers if h * (v[i] - v[j]) < 0}

            a, b = opp(current), opp(prior)
            n = len(peers)
            r = Fraction(len(a - b) - len(b - a), n)
            y = Fraction(2 * len(a) - n, n)
            scale = abs(Fraction(str(calls[t, i])))
            act = (
                ("P" if r > 0.5 and y > 0.5 else "")
                + ("B" if r > 0.5 else "")
                + ("C" if y > 0.5 else "")
                + ("D" if 4 * len(b) < n else "")
            )
            moves.setdefault(t, {})[i] = {
                "actions": act,
                "R": str(r),
                "Y": str(y),
                "r": str(r / scale),
                "y": str(y / scale),
            }
        if t < "2022-01":
            continue
        sums = Counter()
        outcomes = Counter()
        n = 0
        for i, j in permutations(sides, 2):
            if sides[i] != sides[j] or current[i] <= current[j] or prior[i] >= prior[j]:
                continue
            a, b = labels[t, i], labels[t, j]
            flag = (
                "flat"
                if not sign(a) * sign(b)
                else "same"
                if sign(a) == sign(b)
                else "opposite"
            )
            sums[flag] += a - b
            outcomes[flag] += 1
            if flag == "opposite":
                outcomes["net"] += 1 if a > b else -1
            n += 1
        assert months[t]["n"] == n and outcomes == Counter(months[t]["outcomes"])
        annual[t[:4]] += outcomes["net"]
        for k, v in months[t]["effect"].items():
            assert v == pytest.approx(sums[k] / n, abs=1e-10)
    d = z["decomposition"]
    assert (
        annual == d["years"]
        and sum(annual.values()) - max(annual.values()) == d["net_after_best"]
    )
    for k, v in d["effect"].items():
        assert v == pytest.approx(mean(m["effect"][k] for m in months.values()))
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for name, q in z["signal"].items():
        rows = z["audit"][name]["ledger"]
        expected = {
            (t, k) for t, v in moves.items() for k in v if k in g["groups"][name]
        }
        for r in rows:
            t, k = r["origin"], r["city"]
            expected.remove((t, k))
            assert all(r[j] == x for j, x in moves[t][k].items())
            assert r["h"] == sign(calls[t, k]) and r["net"] == -r["h"] * sign(
                labels[t, k]
            )
        assert not expected
        certs(rows, q["bounds"])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_bankswing():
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
