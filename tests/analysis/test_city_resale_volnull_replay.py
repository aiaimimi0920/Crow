"""Recalculate exact conditional counts with integer polynomials and a separate clock."""

from collections import Counter, defaultdict
from datetime import date
from itertools import product
from math import comb, fsum

import pytest

from tests.analysis.test_city_resale_gtv_replay import ROOT, ix, load
from tests.analysis.test_city_resale_landentry_replay import check_stats
from tests.analysis.test_city_resale_volhold_replay import LAST as PARENT
from tests.analysis.test_city_resale_volhold_replay import SHA as PARENT_SHA

LAST = "city-resale-volnull-20261216-v1.json"
SHA = "99cf7b2f931335ca8b4b2ec3ddbe408c7536d88ca6bad85a727d076d406e8d7a"


def week_tape(doc, times, delay):
    def read(name):
        return load(name, doc["inputs"][name])

    rows = read("city-resale-arrival-20261216-v1.json")["reports"]
    gates = read("city-resale-mtdguard-20261216-v1.json")["allowed"]
    expected = {}
    for r in sorted(rows, key=lambda x: (x["period"], x["ready"], x["code"])):
        for t in times:
            day = date.fromisoformat(t)
            if (day - date.fromisoformat(r["period"])).days > 14 or (
                day - date.fromisoformat(r["ready"])
            ).days <= delay:
                continue
            assert r["period"] <= r["ready"]
            chosen = {}
            for k, (v, _) in r["votes"].items():
                if r["source"] == "GJ" and "P" not in gates[r["code"]].get(k, ""):
                    continue
                chosen[k] = v == 1
            expected[t] = {
                "source": r["source"],
                "code": r["code"],
                "votes": chosen if len(chosen) >= 5 else {},
            }
    assert doc["weeks"][str(delay)] == expected
    return expected


def distribution(rows, kind, actual):
    strata = defaultdict(list)
    for k, r in rows:
        if not r["votes"]:
            continue
        key = r[kind] if kind != "sources" else (r["city"], frozenset(r["votes"]))
        strata[k, key].append(r)
    hist = Counter({0: 1})
    n_free = 0
    score = 0
    for v in strata.values():
        hits = [q["net"] for q in v if all(q["votes"].values())]
        n = len(hits)
        score += sum(hits)
        n_free += 0 < n < len(v)
        up, zero, down = [sum(q["net"] == h for q in v) for h in (1, 0, -1)]
        out = Counter()
        for i, j in product(range(up + 1), range(down + 1)):
            if not 0 <= n - i - j <= zero:
                continue
            ways = comb(up, i) * comb(down, j) * comb(zero, n - i - j)
            for x, c in hist.items():
                out[x + i - j] += ways * c
        hist = out
    assert actual["distribution"] == [list(x) for x in sorted(hist.items())]
    assert actual["free"] == n_free and actual["count"] == sum(hist.values())
    assert actual["at_least"] == sum(v for k, v in hist.items() if k >= score)
    assert actual["expected"] == pytest.approx(
        sum(k * v for k, v in hist.items()) / sum(hist.values())
    )


def check(rows, r):
    for k, v in r["matched"].items():
        distribution(rows, k, v)
    selected = [q for _, q in rows if "P" in q["actions"]]
    for a in "PBCD":
        check_stats(
            sorted(
                [q for _, q in rows if a in q["actions"]], key=lambda q: q["origin"]
            ),
            r["audit"][a],
        )
    assert sum(q["parent"] for q in selected) == r["cross"]
    assert sum(q["net"] for q in selected if q["origin"][:7] < "2025-12") == r["early"]
    assert r["drop_city"] == min(
        sum(q["net"] for q in selected if q["city"] != k)
        for k in {None, *(q["city"] for q in selected)}
    )
    assert r["drop_six"] == min(
        sum(q["net"] for q in selected if ix(q["origin"]) - m not in range(6))
        for m in range(ix("2011-04"), ix("2026-06"))
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_volnull():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    weeks = {n: week_tape(doc, source["volumes"], n) for n in (0, 7)}
    for stage, z in doc["publication_proxy"].items():
        old = source["publication_proxy"][stage]["all"]
        for mode in ("original", "weekly", "new", "late"):
            pooled = []
            for key, prior in old.items():
                r = z[mode][key]
                expected = []
                for q in prior["ledger"]:
                    votes = q["votes"]
                    if mode in ("new", "late") and votes:
                        continue
                    if mode != "original":
                        report = weeks[7 if mode == "late" else 0].get(q["origin"])
                        votes = {}
                        if report and q["city"] in report["votes"]:
                            votes[report["source"]] = report["votes"][q["city"]]
                    a = "D" if not votes else "BC" if False in votes.values() else "PB"
                    expected.append(
                        {
                            **q,
                            "actions": a,
                            "votes": votes,
                            "parent": "D" in q["actions"],
                        }
                    )
                assert expected == r["ledger"]
                rows = [(key, q) for q in expected]
                check(rows, r)
                pooled.extend(rows)
                for a in "PBCD":
                    for tag in ("all", "recent"):
                        selected = [
                            q
                            for q in expected
                            if a in q["actions"]
                            and (tag == "all" or q["origin"][:7] >= "2020-07")
                        ]
                        s = r[tag]["scores"]
                        assert s["R"] == prior[tag]["scores"]["R"]
                        assert s[a]["coverage"] == s["R"]["coverage"]
                        assert s[a]["hits"] - s["R"]["hits"] == sum(
                            q["net"] for q in selected
                        )
                        assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                            fsum(q["delta"] for q in selected) / r[tag]["n"], abs=1e-9
                        )
            check(pooled, z[mode]["pooled"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
