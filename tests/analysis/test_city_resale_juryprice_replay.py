"""Independent recount using released integer prices and signed forecasts."""

from collections import Counter
from math import prod

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import check, context
from tests.analysis.test_city_resale_gjshift_replay import ROOT, load
from tests.analysis.test_city_resale_weekjury_replay import LAST as PARENT
from tests.analysis.test_city_resale_weekjury_replay import SHA as PARENT_SHA

LAST = "city-resale-juryprice-20261216-v1.json"
SHA = "b8180de3ace75ae77a7a813053dbf3508801051a8268541ed5a6f4528e8cdc1a"


def vote(value):
    return int(value > 0) - int(value < 0)


def recount(g, dates, prices, z):
    panels = [set(g["groups"][key]) for key in ("joint", "market16")]
    moves = {}
    tables = {}
    for w in g["windows"][19:]:
        ref = w["reference_month"]
        latest = max(t for t, d in dates.items() if d <= w["issued_on"])
        calls = {}
        for k, r in w["cities"].items():
            f = r["forecast_pct"]
            calls[k] = [
                vote(prices[latest][k] - 1000),
                vote(prod(prices[i][k] for i in range(latest - 2, latest + 1)) - 10**9),
                vote(f["N"]),
                vote(f["A"]),
            ]
        tables[ref] = {
            "changes": {k: r[1:] for k, r in calls.items() if len(set(r[1:])) != 1}
        }
        for keys in panels:
            tables[ref][str(len(keys))] = {
                a: [sum(calls[k][i] == s for k in keys) for s in (-1, 0, 1)]
                for i, a in enumerate("MQNA")
            }
        for k, (m, _, _, h) in calls.items():
            if m * h != 1:
                continue
            inside = int(k in panels[1])

            def wins(j, i, s, calls=calls):
                keys = panels[j]
                return len([q for q in keys if calls[q][i] == s]) > len(keys) // 2

            def split(i, inside=inside, h=h, wins=wins):
                return wins(inside, i, -h) and wins(1 - inside, i, h)

            actions = ""
            if wins(0, 0, -h) and wins(1, 0, -h):
                actions = "PB" if wins(0, 1, h) and wins(1, 1, h) else "B"
            if split(0):
                actions += "C"
            if split(1):
                actions += "D"
            moves.setdefault(w["origin"], {})[k] = {
                "actions": actions,
                "reference": ref,
                "prior": split(3),
            }
    assert tables == z["counts"]
    for key, bucket in z["signal"].items():
        for arm in "PBCD":
            events = [r for r in z["audit"][key]["ledger"] if arm in r["actions"]]
            monthly = Counter()
            for r in events:
                monthly[r["reference"]] += r["net"]
            s = bucket[arm]
            assert dict(monthly) == s["monthly_net"]
            assert [
                sum(vote(n) == j for n in monthly.values()) for j in (1, -1, 0)
            ] == s["balance"]
            for name, subset in [
                ("later", [r for r in events if r["origin"][:7] >= "2023-03"]),
                (
                    "outside",
                    [
                        r
                        for r in events
                        if r["reference"] < "2013-10"
                        or "2014-08" < r["reference"] < "2014-11"
                        or r["reference"] > "2015-09"
                    ],
                ),
            ]:
                assert s[name]["n"] == len(subset)
                assert s[name]["net"] == sum(r["net"] for r in subset)
                assert s[name]["delta"] == pytest.approx(
                    sum(r["delta"] for r in subset)
                )
    return moves


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_juryprice():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)

    def rebuild(stage, g, days, ticks):
        return recount(g, days, ticks, doc["publication_proxy"][stage])

    check(doc, panel, dates, prices, rebuild)
