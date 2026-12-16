"""Verify each partition with direct masked matches, not the incremental leaf table."""

from collections import defaultdict
from itertools import pairwise, product
from math import fsum, prod
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_ageturn_replay import LAST as PARENT
from tests.analysis.test_city_resale_ageturn_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bearpath_replay import combine, totals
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

LAST = "city-resale-turnfern-20261216-v1.json"
SHA = "c5401bb2891bdf5c258b6a8b51e6f6d662cab0e1bd14ad4eeb9b19045dac09dd"
GROUPS = ("primary", "other48", "market16")


def vectors(g, s, fs, prices, dates, donors, members):
    windows = g["windows"]
    out = {}
    for i, w in enumerate(windows[20:], 20):
        t = w["origin"]
        u = windows[i - 1]["origin"]
        m = ix(t) - (2 if s == "initial" else 1)
        assert (
            ix(w["reference_month"]) == m and dates[m] <= w["issued_on"] < dates[m + 1]
        )
        for k in set(donors) | set(members):
            f = fs[s, t, k]["R"]
            d = sign(f)
            if not d or sign(fs[s, u, k]["R"]) != -d:
                continue
            peers = [j for j in donors if j != k]
            a, b, c = [prices[n][k] - 1000 for n in (m - 2, m - 1, m)]
            changes = [
                (sign(fs[s, u, j]["R"]) * d, sign(fs[s, t, j]["R"]) * d) for j in peers
            ]
            out[t, k] = [
                abs(f) < abs(fs[s, u, k]["R"]),
                fs[s, t, k]["J"] * d < 0,
                all(
                    fs.get((s, x["origin"], k), {"R": 0})["R"] * d < 0
                    for x in windows[i - 3 : i]
                ),
                c * d < 0,
                d * ((1000 + a) * (1000 + b) * (1000 + c) - 10**9) < 0,
                d * (c - (a + b) / 2) < 0,
                sum(v < 0 for _, v in changes) > len(peers) / 2,
                sum((prices[m][j] - 1000) * d < 0 for j in peers) > len(peers) / 2,
                changes.count((1, -1)) > changes.count((-1, 1)),
            ]
    return out


def target(f, y):
    return [int(y * f < 0), int(sign(f) * y < 0.75 * abs(f))]


def probability(records, bits):
    x = np.array([r[0] for r in records])
    w = np.array([r[1] for r in records])
    y = np.array([r[2] for r in records])
    average = np.average(y, axis=0, weights=w)
    same = x == bits
    scores = [average]
    for third in ((None,), range(6, 9)):
        probs = []
        for a, b, c in product(range(3), range(3, 6), third):
            mask = same[:, a] & same[:, b]
            if c is not None:
                mask &= same[:, c]
            ws = w * mask
            probs.append((ws @ y + 2 * average) / (ws.sum() + 2))
        scores.append(np.mean(probs, axis=0))
    return np.array(scores).T


def reconstruct(s, g, fs, truth, dates, prices, keys, donors):
    assert set(donors).isdisjoint(keys + g["groups"]["primary"])
    feats = vectors(g, s, fs, prices, dates, donors, keys)
    pool = defaultdict(list)
    for (t, k), bits in feats.items():
        if k in donors:
            pool[t].append((bits, target(fs[s, t, k]["R"], truth[t, k])))
    out = {}
    for w in g["windows"]:
        t = w["origin"]
        history = [u for u in pool if ix(u) + 6 < ix(w["reference_month"])]
        for u in history:
            assert all(dates[n] < w["issued_on"] for n in range(ix(u) + 1, ix(u) + 7))
        records = [(x, 1 / len(pool[u]), y) for u in history for x, y in pool[u]]
        for k in keys:
            if (t, k) not in feats:
                continue
            f = fs[s, t, k]["R"]
            y = truth[t, k]
            d = sign(f)
            ticks = [prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)]
            bits = feats[t, k]
            p = probability(records, bits) if len(history) >= 12 else None
            flags = ""
            if p is not None:
                flags = "".join(
                    a
                    for a, z in zip(
                        "PBCD", (p[0, 2], p[0, 1], p[0, 2], p[1, 2]), strict=True
                    )
                    if round(float(z), 12) > 0.5
                )
            out[t, k] = {
                "bits": bits,
                "p": p,
                "months": len(history),
                "last": max(history, default=None),
                "actions": flags,
                "R": f,
                "net": -sign(y) * d,
                "truth": target(f, y),
                "h": d,
                "adverse": -d * sign(prod(2 * b + d for b in ticks) - 2000**6),
                "issued": w["issued_on"],
                "month": w["reference_month"],
                "stage": s,
            }
    return out


def check_risk(rows, v):
    data = [r for r in rows if r["p"] is not None]
    for i, item in enumerate(v):
        if not data:
            assert item is None
            continue
        months = {r["origin"] for r in data}
        assert item["n"] == len(data) and item["months"] == len(months)
        for j in range(3):
            by_month = defaultdict(list)
            for r in data:
                by_month[r["origin"]].append((r["truth"][i] - r["p"][i][j]) ** 2)
            assert item["row"][j] == pytest.approx(
                mean(a for b in by_month.values() for a in b), abs=1e-10
            )
            assert item["month"][j] == pytest.approx(
                mean(map(mean, by_month.values())), abs=1e-10
            )


def check_scores(v, seq, keys, fs, s, truth, actions):
    items = []
    for t in seq:
        for k in keys:
            r = fs[s, t, k]["R"]
            flags = actions.get((t, k), "")
            for a in "RJAPBCD":
                x = r
                if a == "J":
                    x = fs[s, t, k]["J"]
                elif a == "A" and (t, k) in actions:
                    x = r / 2
                elif a in flags:
                    x = r * (-0.5 if a in "PB" else 0.5)
                items.append((a, x, truth[t, k], r))
    for a, q in v.items():
        batch = [(x, y, r) for arm, x, y, r in items if arm == a]
        assert q["hits"] == sum(sign(x) == sign(y) for x, y, r in batch)
        assert q["coverage"] == sum(x != 0 for x, y, r in batch)
        assert q["mae"] == pytest.approx(
            fsum(abs(x - y) for x, y, r in batch) / len(batch), abs=1e-10
        )
        assert q["wrong_loss"] == pytest.approx(
            fsum(abs(x - y) for x, y, r in batch if sign(r) != sign(y)), abs=1e-8
        )


def all_turns(g, s, keys, fs):
    seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
    return seq, {
        (t, k): ""
        for u, t in pairwise(seq)
        for k in keys
        if fs[s, u, k]["R"] * fs[s, t, k]["R"] < 0
    }


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_turnfern():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    groups = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in GROUPS:
            keys = g["groups"][group]
            donors = g["groups"]["market16" if group == "other48" else "other48"]
            want = reconstruct(s, g, fs, truth, dates, prices, keys, donors)
            q = results[s][group]
            rows = q["ledger"]
            seq, acts = all_turns(g, s, keys, fs)
            for r in rows:
                key = r["origin"], r["city"]
                x = want.pop(key)
                p = x.pop("p")
                if p is None:
                    assert r["p"] is None
                else:
                    np.testing.assert_allclose(r["p"], p, atol=6e-13, rtol=0)
                assert {k: r[k] for k in x} == x
                assert key in acts
                acts[key] = x["actions"]
            assert not want
            groups[group].extend(rows)
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[tag]
                part = [r for r in rows if r["origin"] in batch]
                check_scores(v["scores"], batch, keys, fs, s, truth, acts)
                check_risk(part, v["risk"])
                for a in "PB":
                    keep = [r for r in part if a in r["actions"]]
                    z = v["audit"][a]
                    assert totals(keep) == [z[j] for j in ("n", "net", "adverse")]
                    assert z["drop_city"] == min(
                        [z["net"]]
                        + [sum(r["net"] for r in keep if r["city"] != k) for k in keys]
                    )
                    assert z["drop_six"] == min(
                        [z["net"]]
                        + [
                            sum(
                                r["net"]
                                for r in keep
                                if not 0 <= ix(r["origin"]) - ix(t) < 6
                            )
                            for t in batch
                        ]
                    )
    for group, rows in groups.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
            assert z[group]["local"] == combine(
                [{**r, "actions": "P"} for r in rows if "B" in r["actions"]]
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
