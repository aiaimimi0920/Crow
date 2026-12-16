from collections import Counter
from math import prod

import pytest

from tests.analysis.test_city_resale_bearrelay_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearrelay_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bearvintage_replay import check_scores, runs
from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER

LAST = "city-resale-bearexit-20261216-v1.json"
SHA = "09bcd2e9ca1798f80b8c13ece14b9f78860c1a602cc033779580f54589d98417"


KEYS = ("primary", "other48", "market16")


def reconstruct(stage, g, prices, fs, spans):
    rows = {}
    pools = [set(g["groups"][name]) for name in ("joint", "market16")]
    seq = g["windows"]
    for i in range(20, len(seq)):
        w = seq[i]
        t = w["origin"]
        m = ix(t) - (2 if stage == "initial" else 1)
        for k in w["cities"]:
            n = spans.get((ix(t) - 1, k))
            if not n or fs[stage, t, k]["R"] <= 0:
                continue
            counts = []
            both = True
            for pool in pools:
                others = {
                    j for j in pool - {k} if fs[stage, seq[i - 1]["origin"], j]["R"] < 0
                }
                a = sum(fs[stage, t, j]["R"] < 0 for j in others)
                b = sum(prices[m][j] < 1000 for j in others)
                both = both and len(others) >= 3 and min(a, b) > len(others) / 2
                counts.append([len(others), a, b])
            upper = prod(2 * prices[j][k] + 1 for j in range(m - 2, m + 1))
            weak = upper < 2000**3
            actions = ""
            if both and weak:
                actions = "P" if n >= 6 else "B"
            if n >= 6:
                actions += ("C" if both else "") + ("D" if weak else "")
            rows[t, k] = (t, n, counts, upper, actions)
            if i + 1 < len(seq):
                u = seq[i + 1]["origin"]
                if fs[stage, u, k]["R"] > 0:
                    rows[u, k] = rows[t, k]
    return rows


def compare(z, keys, g, stage, fs, truth, rows):
    seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
    for tag, batch in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        q = z[tag]
        for mode in ("once", "second", "both"):
            data = {
                (t, k): r
                for (t, k), r in rows.items()
                if t >= batch[0]
                and (mode == "both" or (mode == "once") == (r["source"] == t))
            }
            check_scores(q[mode], keys, batch, fs, stage, truth, data)
            for a in "PBCD":
                v = [r for r in data.values() if a in r["actions"]]
                s = q[mode]["audit"][a]
                assert s["n"] == len(v)
                assert s["net"] == sum(r["net"] for r in v)
                assert s["adverse"] == sum(r["adverse"] for r in v)
                assert q[mode]["outside"][a] == sum(
                    r["net"] for r in v if int(r["origin"][:4]) not in (2014, 2021)
                )
        for d in ("short", "long"):
            pairs = Counter()
            counts = Counter()
            for (t, k), r in rows.items():
                if r["source"] < batch[0] or (d == "long") != (r["span"] >= 6):
                    continue
                if r["source"] == t:
                    counts[sign(truth[t, k])] += 1
                else:
                    pairs[
                        str(sign(truth[r["source"], k])) + ":" + str(sign(truth[t, k]))
                    ] += 1
            assert q[d] == {
                "n": sum(counts.values()),
                "wrong": counts[-1],
                "right": counts[1],
                "pairs": pairs,
            }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_bearexit():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        truth = outcomes(stage, g, prices, dates)
        spans = runs(g, stage, fs)
        expected = reconstruct(stage, g, prices, fs, spans)
        for group in KEYS:
            keys = g["groups"][group]
            z = doc["publication_proxy"][stage][group]
            rows = {(r["origin"], r["city"]): r for r in z["ledger"]}
            assert len(rows) == len(z["ledger"])
            for (t, k), r in rows.items():
                assert k in keys
                assert (
                    r["source"],
                    r["span"],
                    r["counts"],
                    r["upper"],
                    r["actions"],
                ) == expected.pop((t, k))
                assert r["net"] == -sign(truth[t, k])
                assert r["adverse"] == -sign(
                    prod(2 * prices[ix(t) + j][k] + 1 for j in range(1, 7)) - 2000**6
                )
                f = r["forecast"]
                assert fs[stage, t, k]["R"] == f
                assert r["delta"] == pytest.approx(
                    abs(truth[t, k] + f / 2) - abs(truth[t, k] - f), abs=1e-8
                )
            compare(z, keys, g, stage, fs, truth, rows)
        assert not expected
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
