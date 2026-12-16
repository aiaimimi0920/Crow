"""Re-poll each city and inspect the exact adjacent release pairs explicitly."""

import pytest

from tests.analysis.test_city_resale_alarmcohort_replay import LAST as PARENT
from tests.analysis.test_city_resale_alarmcohort_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-votelatch-20261216-v1.json"
SHA = "ff857e80c2293f40d60ba7f0b64a06598a086d1b9837e7ff2fd430ff98254cc1"


def recreate(panel, votes, stage, prices, margin):
    moves = {}
    g = panel[stage]
    for i, w in enumerate(g["windows"]):
        if i < 20:
            continue

        def cells(s, j, w=w):
            x = votes[s]["windows"][j]
            assert x["issued_on"] <= w["issued_on"]
            return x["cities"]

        for k, r in w["cities"].items():
            f = r["forecast_pct"]
            if f["A"] <= 0 or f["L"] <= 0 or prices[ix(w["reference_month"])][k] < 1000:
                continue
            keys = set(g["groups"]["joint"]) - {k}
            n = len(keys)

            def simple(s, j, keys=keys):
                c = cells(s, j)
                return {u for u in keys if c[u]["forecast_pct"]["T"] > 0}

            def board(s, j, keys=keys, n=n):
                c = cells(s, j)
                x = sum(c[u]["forecast_pct"]["L"] < 0 for u in keys)
                y = len(simple(s, j))
                z = sum(c[u]["forecast_pct"]["T"] < 0 for u in keys)
                return [n, x, y, int(y > n // 2) - int(z > n // 2)]

            def diverge(s, j, n=n):
                if j < 19:
                    return False
                _, a, b, _ = board(s, j)
                return a > n // 2 + margin and b > n // 2 + margin

            def stop(s, j, n=n):
                _, a, b, _ = board(s, j)
                return a > n // 2 + margin and b <= n // 2 - margin

            def churn(s, j, i=i):
                a = simple(s, j)
                b = simple(stage, i)
                return [len(a - b), len(b - a)]

            def day(s, j):
                return panel[s]["windows"][j]["issued_on"]

            if not stop(stage, i):
                continue
            first = "initial"
            rev = "revision"
            early = []
            if stage == first:
                if diverge(rev, i - 1) and diverge(first, i - 1):
                    early = [day(first, i - 1), day(rev, i - 1)]
                elif (
                    stop(rev, i - 1) and diverge(first, i - 1) and diverge(first, i - 2)
                ):
                    early = [day(first, i - 2), day(first, i - 1)]
            elif diverge(first, i) and diverge(first, i - 1):
                early = [day(first, i - 1), day(first, i)]
            one = diverge(stage, i - 1)
            two = one and diverge(stage, i - 2)
            if not one and not early:
                continue
            keep = two
            for j in (i - 1, i - 2):
                if keep:
                    u = g["windows"][j]["cities"][k]["forecast_pct"]
                    keep = u["A"] < 0 < u["L"]
            flags = dict(zip("PBCD", [two, keep, one, early], strict=True))
            moves.setdefault(w["origin"], {})[k] = {
                "actions": "".join(a for a, value in flags.items() if value),
                "board": board(stage, i),
                "early": early,
                "prior": [board(stage, j) for j in range(max(19, i - 2), i)],
                "shift": churn(stage, i - 1),
                "same": churn(rev, i - 1) if stage == first else None,
            }
    return moves


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_latch():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    key = "city-resale-votetwin-20261215-v1.json"
    votes = load(key, doc["inputs"][key])["publication_proxy"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for j, target in enumerate((z, z["strong"])):
            moves = recreate(panel, votes, stage, prices, j)
            assert target["rows"] == moves
            verify_stats(target, g, labels, moves)
            if j == 0:
                verify_loss(target, g, labels, moves)
            for tag, q in target["signal"].items():
                for a in "PBCD":
                    rows = [
                        (t, k, r["board"][-1])
                        for t, b in moves.items()
                        for k, r in b.items()
                        if k in g["groups"][tag] and a in r["actions"]
                    ]
                    for stat in ("zero", "negative", "outside"):
                        vals = [
                            labels[t, k]
                            for t, k, s in rows
                            if {
                                "zero": s == 0,
                                "negative": s < 0,
                                "outside": not t.startswith("2021"),
                            }[stat]
                        ]
                        assert q[a][stat]["n"] == len(vals)
                        assert q[a][stat]["net"] == sum(
                            int(x < 0) - int(x > 0) for x in vals
                        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
