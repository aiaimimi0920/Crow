"""Price-only replay: reconstruct latest setbacks in chronological order."""

from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_gtv_replay import ROOT, context, ix, load
from tests.analysis.test_city_resale_landentry_replay import check_stats
from tests.analysis.test_city_resale_volstrata_replay import LAST as PARENT
from tests.analysis.test_city_resale_volstrata_replay import SHA as PARENT_SHA

LAST = "city-resale-diprecover-20261216-v1.json"
SHA = "21a416c3707b1f3efd8763f6804c999017bc9f1c2ced61f8b22c1ff9ea1b97ca"


def rebuild(g, city, m, day, dates, prices):
    result = []
    for group in ("joint", "market16"):
        members = set(g["groups"][group]) - {city}
        if any(not members <= prices.get(i, {}).keys() for i in range(m - 5, m + 1)):
            return None, ""
        assert max(dates[i] for i in range(m - 5, m + 1)) <= day
        turns = {}
        for i in range(m - 3, m):
            for k in members:
                if (
                    prices[i - 2][k] > 1000
                    and prices[i - 1][k] > 1000
                    and prices[i][k] < 1000
                ):
                    move = prices[i + 1][k]
                    turns[k] = [i - m + 5, move * prices[i][k] > 1000000, move > 1000]
        result.append(
            {
                "turns": turns,
                "n": len(turns),
                "recover": sum(v[1] for v in turns.values()),
                "bounce": sum(v[2] for v in turns.values()),
                "eligible": len(members),
                "up": sum(prices[m][k] > 1000 for k in members),
            }
        )
    flags = ""
    if min(v["n"] for v in result) >= 3 and all(
        v["recover"] > v["n"] // 2 for v in result
    ):
        flags += "P"
    count = sum(v["n"] for v in result)
    if count >= 6:
        if sum(v["recover"] for v in result) > count // 2:
            flags += "B"
        if sum(v["bounce"] for v in result) > count // 2:
            flags += "C"
    if all(v["up"] > v["eligible"] // 2 for v in result):
        flags += "D"
    return result, flags


def counts(rows):
    return {
        "n": len(rows),
        "net": sum(r["net"] for r in rows),
        "adverse": sum(r["adverse"] for r in rows),
    }


def verify(rows, report):
    for a in "PBCD":
        selected = sorted(
            [r for r in rows if a in r["actions"]], key=lambda r: r["origin"]
        )
        check_stats(selected, report["audit"][a])
        if "all" in report:
            for tag in ("all", "recent"):
                q = [
                    r for r in selected if tag == "all" or r["origin"][:7] >= "2020-07"
                ]
                s = report[tag]["scores"]
                assert s[a]["hits"] - s["R"]["hits"] == sum(r["net"] for r in q)
                assert s[a]["coverage"] == s["R"]["coverage"]
                assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                    fsum(r["delta"] for r in q) / report[tag]["n"], abs=1e-9
                )
    for k in ("next_up", "gap_up", "reclaim"):
        assert (
            counts([r for r in rows if r["hindsight_only"][k]])
            == report["hindsight_only"][k]
        )
    active = [r for r in rows if "P" in r["actions"]]
    enough = [
        r for r in rows if r["ballots"] and min(v["n"] for v in r["ballots"]) >= 3
    ]
    assert counts([r for r in rows if r not in enough]) == report["insufficient"]
    assert counts([r for r in enough if r not in active]) == report["opposite"]
    assert counts([r for r in rows if "P" in r["late"]]) == report["late"]
    assert counts([r for r in active if not r["prior"]]) == report["fresh"]
    assert (
        counts(
            [
                r
                for r in active
                if r["origin"][:4] != "2019"
                and r["origin"][:7] < "2025-12"
                and r["city"] not in ("北京", "成都", "南昌")
            ]
        )
        == report["outside"]
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_diprecover():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        pooled = []
        for key in ("primary", "other48", "market16"):
            ref = source["publication_proxy"][stage][key]
            report = z[key]
            old = {(q["origin"], q["city"]): q for q in ref["ledger"]}
            for r in report["ledger"]:
                t, k = r["origin"], r["city"]
                q = old.pop((t, k))
                m = ix(t) - (2 if stage == "initial" else 1)
                assert (
                    ix(r["month"])
                    == m
                    == max(i for i, d in dates.items() if d <= r["issued"])
                )
                assert (r["ballots"], r["actions"]) == rebuild(
                    g, k, m, r["issued"], dates, prices
                )
                assert r["late"] == rebuild(g, k, m - 1, r["issued"], dates, prices)[1]
                assert all(
                    r[j] == q[j] for j in ("net", "adverse", "issued", "delta", "h")
                )
                assert r["prior"] == ("P" in q["actions"])
                ticks = [prices[i][k] for i in range(m, ix(t) + 1)]
                assert min(dates[i] for i in range(m + 1, ix(t) + 1)) > r["issued"]
                assert r["hindsight_only"] == {
                    "ticks": ticks,
                    "next_up": ticks[1] > 1000,
                    "gap_up": prod(ticks[1:]) > 1000 ** (len(ticks) - 1),
                    "reclaim": ticks[0] < 1000 and prod(ticks[:2]) > 1000000,
                }
            assert not old
            for tag in ("all", "recent"):
                for a in "JAR":
                    assert report[tag]["scores"][a] == ref[tag]["scores"][a]
            verify(report["ledger"], report)
            pooled.extend(report["ledger"])
        verify(pooled, z["pooled"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
