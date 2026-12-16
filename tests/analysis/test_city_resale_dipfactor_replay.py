"""Direct three-print trend, first turns, independent pool membership and all scores."""

from itertools import product
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_dipcarry_replay import LAST as PARENT
from tests.analysis.test_city_resale_dipcarry_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import ROOT, context, ix, load, sign
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-dipfactor-20261216-v1.json"
SHA = "b40d1844a52e0c7f24be86e9148ed8fdfb095a413188caed5714ac8f6f9d4fcc"


def simple(prices, k, m):
    delta = prod(prices[j][k] for j in range(m - 2, m + 1)) - 10**9
    return delta / (
        -2 * 10**7 if sign(delta) * sign(prices[m][k] - 1000) == -1 else 10**7
    )


def measures(rows, q, fs, models):
    assert q["n"] == len(rows)

    def score(a, keys, s):
        values = [
            (fs["revision", t, k][a] * (-0.5 if (t, k) in keys else 1), r[0])
            for (t, k), r in rows.items()
        ]
        assert sum(sign(x) == sign(y) for x, y in values) == s["hits"]
        assert sum(bool(sign(x)) for x, y in values) == s["coverage"]
        assert fsum(abs(x - y) for x, y in values) / len(values) == pytest.approx(
            s["mae"], abs=1e-10
        )

    events = {(r["origin"], r["city"]): r for r in q["ledger"]}
    assert len(events) == len(q["ledger"])
    for a in models:
        score(a, set(), q["base"][a])
    for a, b in product(models, repeat=2):
        s = q["scores"][a + b]
        keys = {
            key for key, v in events.items() if a in v["local"] and b in v["ballots"]
        }
        score(a, keys, s)
        assert s["actions"] == len(keys)
        for j, c in enumerate(("net", "adverse", "delete")):
            assert s[c] == sum(rows[key][j + 1] for key in keys)
        assert s["drop_six"] == min(
            [
                s["net"],
                *(
                    sum(rows[t, k][1] for t, k in keys if not 0 <= ix(t) - start < 6)
                    for start in range(
                        min(ix(t) for t, _ in rows) - 5, max(ix(t) for t, _ in rows) + 1
                    )
                ),
            ]
        )
        if a == "R":
            orig = {
                key
                for key, v in events.items()
                if "R" in v["local"] and "R" in v["ballots"]
            }
            for tag, unique in (("added", keys - orig), ("lost", orig - keys)):
                assert s[tag] == [len(unique), sum(rows[key][1] for key in unique)]


def decisions(models, fs, pools, prev, t, ticks):
    votes = {a: {} for a in models}
    for a in models:
        for k in pools[0] | pools[1]:
            x, y, z = [
                sign(fs[s, u, k][a])
                for s, u in (("revision", prev), ("initial", t), ("revision", t))
            ]
            if (x, y, z) in ((1, 1, -1), (-1, -1, 1)):
                votes[a][k] = z
    out = {}
    for k in pools[0] | pools[1]:
        if ticks[k] > 998:
            continue
        local = [a for a in models if votes[a].get(k) == -1]
        if not local:
            continue
        accepted = {}
        for a, v in votes.items():
            n = len(v.keys() - {k})
            net = [sum(v[j] for j in (v.keys() & pool) - {k}) for pool in pools]
            if n and all(i >= 0 for i in net):
                accepted[a] = net + [n]
        if accepted:
            out[t, k] = (local, accepted)
    return out


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipfactor():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    g = panel["revision"]
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    early = set(prices[ix("2011-06")])
    for s, lag in (("initial", 2), ("revision", 1)):
        for w in panel[s]["windows"]:
            t = w["origin"]
            m = ix(t) - lag
            assert dates[m] <= w["issued_on"] < dates[m + 1]
            for k in early | w["cities"].keys():
                fs.setdefault((s, t, k), {})["U"] = simple(prices, k, m)
    for tag, models, groups in (
        ("fixed", "U", ("primary", "extra", "peers")),
        ("full", "JARU", ("primary", "other48", "market16")),
    ):
        pools = [set(g["groups"][j]) for j in ("joint", "market16")]
        if tag == "fixed":
            pools = [v & early for v in pools]
        moves = {}
        windows = g["windows"]
        for i in range(1 if tag == "fixed" else 20, len(windows)):
            t = windows[i]["origin"]
            moves.update(
                decisions(
                    models, fs, pools, windows[i - 1]["origin"], t, prices[ix(t) - 1]
                )
            )
        for key, group in zip(groups, ("primary", "other48", "market16"), strict=True):
            members = (pools[0] | pools[1]) & set(g["groups"][group])
            periods = (
                {"early": windows[:9], "bridge": windows[9:19], "later": windows[19:]}
                if tag == "fixed"
                else {
                    "all": windows if key == "primary" else windows[19:],
                    "recent": windows[-70:],
                }
            )
            for p, batch in periods.items():
                q = doc["publication_proxy"]["revision"][tag][key][p]
                rows = {}
                for w in batch:
                    t = w["origin"]
                    for k in members:
                        v = [prices[ix(t) + j][k] for j in range(1, 7)]
                        y = (prod(v) - 10**18) / 10**16
                        v2 = v.copy()
                        v2.remove(max(v))
                        rows[t, k] = (
                            y,
                            sign(y),
                            sign(prod(2 * x - 1 for x in v) - 2000**6),
                            sign(prod(v2) - 10**15),
                        )
                assert {
                    (r["origin"], r["city"]): (r["local"], r["ballots"])
                    for r in q["ledger"]
                } == {x: moves[x] for x in rows.keys() & moves.keys()}
                for r in q["ledger"]:
                    assert rows[r["origin"], r["city"]][1:] == (
                        r["net"],
                        r["adverse"],
                        r["delete"],
                    )
                measures(rows, q, fs, models)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
