"""Independent rank fractions, turnover reconstruction and month-balanced error accounting."""

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from math import fsum, prod
from statistics import fmean

import pytest

from tests.analysis.test_city_resale_synthfold_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthfold_replay import (
    MIRROR,
    SPAN,
    combine,
    outside,
)
from tests.analysis.test_city_resale_synthfold_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)
from tests.analysis.test_city_resale_volhold_replay import LAST as VOL
from tests.analysis.test_city_resale_volhold_replay import SHA as VOL_SHA
from tests.analysis.test_city_resale_volhold_replay import verify_sources

LAST = "city-resale-synthbase-20261216-v1.json"
SHA = "48e8a5ac638991ec51ff4d8c7a71a8221693451ebeb157c528a4ca51eea5e0cd"


def weights(peers, k, m, prices):
    out = {"near": {}, "far": {}}
    for i in range(3):
        pool = sorted(peers)[i::3]
        if k in pool:
            continue
        costs = {
            j: sum((prices[u][k] - prices[u][j]) ** 2 for u in range(m - 38, m - 2))
            for j in pool
        }
        for j, v in costs.items():
            lower = sum(x < v for x in costs.values())
            equal = sum(x == v for x in costs.values())
            near = Fraction(min(equal, max(6 - lower, 0)), equal)
            if near:
                out["near"][j] = near
            if near < 1:
                out["far"][j] = 1 - near
    return out


def validate_basket(b, w, r, prices, fs, truth):
    s, t, k = r["stage"], r["origin"], r["city"]
    m = ix(r["month"])
    n = sum(w.values())
    total = sum(b["weights"].values())
    assert {j: Fraction(v, total) for j, v in b["weights"].items()} == {
        j: v / n for j, v in w.items()
    }

    def growth(j, d):
        return (
            Fraction(prod(2 * prices[u][j] + d for u in range(m - 2, m + 1)), 2000**3)
            * 100
            - 100
        )

    market = (
        sum(
            Fraction(round(Decimal(str(fs[s, t, j]["R"])), 12)) * v
            for j, v in w.items()
        )
        / n
    )

    def diff(d):
        return growth(k, d) - sum(growth(j, -d) * v for j, v in w.items()) / n

    x = diff(0)
    stress = market + diff(-1)
    u = fsum(truth[t, j] * v for j, v in w.items()) / n
    assert (b["M"], b["x"], b["stress"]) == tuple(map(float, (market, x, stress)))
    assert b["U"] == pytest.approx(u, abs=1e-10)
    moves = [
        prices[a][k] - sum(prices[a][j] * v for j, v in w.items()) / n
        for a in (m, m - 1, m - 2)
    ]
    held = moves[0] > 0 and moves[0] >= (moves[1] + moves[2]) / 2
    assert b["held"] == held
    return market < 0 < stress, held


def check_bias(q):
    for tag, stats in q["bias"].items():
        batch = []
        months = defaultdict(set)
        for r in q["ledger"]:
            months[r["origin"]].add("D" in r["actions"])
        for r in q["ledger"]:
            flag = "D" in r["actions"]
            peers = months[r["origin"]]
            names = ["all", r["state"]]
            if "B" in r["actions"]:
                names.append("B_" + r["state"])
            if flag:
                names.append("selected")
            if len(peers) == 2:
                names.append("paired" if flag else "controls")
            if True not in peers:
                names.append("elsewhere")
            if tag in names:
                batch.append(r)
        dates = {r["origin"] for r in batch}
        assert stats["n"] == len(batch) and stats["months"] == len(dates)
        assert stats["net"] == sum(r["net"] for r in batch)
        for a in ("near", "far"):
            data = []
            for r in batch:
                b = r["baskets"][a]
                gap = r["y"] - b["U"]
                data.append(
                    (
                        r["origin"],
                        b["M"] - b["U"],
                        b["x"] - gap,
                        b["M"] + b["x"] - r["y"],
                        gap,
                    )
                )
            st = stats[a]
            assert st["over"] == sum(v[1] > 0 for v in data)
            assert st["positive_gap"] == sum(v[-1] > 0 for v in data)
            expected = (
                [] if not data else [fmean(v[i] for v in data) for i in (1, 2, 3)]
            )
            assert st["mean"] == pytest.approx(expected)
            by_month = (
                []
                if not data
                else [
                    fmean(fmean(v[i] for v in data if v[0] == d) for d in dates)
                    for i in (1, 2, 3)
                ]
            )
            assert st["monthly"] == pytest.approx(by_month)


def check_scores(q, seq, keys, values, truth, rows):
    for name, times in (
        ("all", seq),
        ("recent", seq[-70:]),
        ("late", seq[-52:]),
        ("other", seq),
        ("outside", [t for t in seq if outside(t)]),
    ):
        cells = [(t, k) for t in times for k in keys if name != "other" or k != "北京"]
        z = q[name]
        assert len(cells) == z["n"]
        for a, result in z["scores"].items():
            assert result["hits"] == sum(
                sign(values[j][a]) == sign(truth[j]) for j in cells
            )
            assert result["coverage"] == sum(bool(sign(values[j][a])) for j in cells)
            assert result["mae"] == pytest.approx(
                fsum(abs(values[j][a] - truth[j]) for j in cells) / len(cells),
                abs=1e-10,
            )
            if a not in z["audit"]:
                continue
            active = [rows[j] for j in cells if j in rows and a in rows[j]["actions"]]
            audit = z["audit"][a]
            assert len(active) == audit["n"] and audit["net"] == sum(
                r["net"] for r in active
            )
            assert audit["adverse"] == sum(r["adverse"] for r in active)
            assert audit["early"] == sum(
                r["net"] for r in active if r["origin"] < seq[-5]
            )
            assert audit["drop_city"] == min(
                sum(r["net"] for r in active if r["city"] != k) for k in [None, *keys]
            )
            assert audit["drop_six"] == min(
                sum(r["net"] for r in active if not u <= ix(r["origin"]) < u + 6)
                for u in range(ix(seq[0]) - 6, ix(seq[-1]) + 1)
            )


def cap_values(keys, seq, s, group, fs, mirror, span):
    flipped = {
        (r["origin"], r["city"])
        for r in mirror[s][group]["ledger"]
        if "F" in r["actions"]
    }
    limits = {
        (r["origin"], r["city"]): r["fit"]["value"] for r in span[s][group]["ledger"]
    }
    values = {}
    for t in seq:
        for k in keys:
            v = fs[s, t, k].copy()
            b = limits.get((t, k))
            f = v["R"]
            cap = (
                -f / 2
                if (t, k) in flipped
                else sign(f) * b
                if b and 0 < b < abs(f)
                else f
            )
            v.update(dict.fromkeys("PBCD", cap))
            v["cap"] = cap
            values[t, k] = v
    return values


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthbase():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["inputs"][VOL] == VOL_SHA

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    volumes = verify_sources(load(VOL, VOL_SHA))
    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    prev, mirror, span = map(read, (PARENT, MIRROR, SPAN))
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        peers = g["groups"]["other48"]
        for group in GROUPS:
            q = results[s][group]
            keys = g["groups"][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert len(rows) == len(q["ledger"]) == len(prev[s][group]["ledger"])
            for p in prev[s][group]["ledger"]:
                t, k = p["origin"], p["city"]
                r = rows[t, k]
                m = ix(t) - (2 if s == "initial" else 1)
                assert ix(r["month"]) == m and r["issued"] == p["issued"] >= t
                assert all(dates[u] <= r["issued"] for u in range(m - 38, m + 1))
                v = values[t, k]
                assert r["R"] == v["R"] < 0 and r["cap"] == v["cap"]
                assert r["value"] == min(abs(v["R"]) / 2, abs(v["cap"]))
                assert r["net"] == sign(truth[t, k]) and r["y"] == pytest.approx(
                    truth[t, k], abs=1e-10
                )
                assert r["adverse"] == sign(
                    prod(2 * prices[u][k] - 1 for u in range(ix(t) + 1, ix(t) + 7))
                    - 2000**6
                )
                parts = weights(peers, k, m, prices)
                signal, held = map(
                    all,
                    zip(
                        *(
                            validate_basket(r["baskets"][a], w, r, prices, fs, truth)
                            for a, w in parts.items()
                        ),
                        strict=True,
                    ),
                )
                votes = volumes[t].get(k, {})
                assert votes == r["votes"]
                state = (
                    "missing"
                    if not votes
                    else "other"
                    if False in votes.values()
                    else "expanding"
                )
                assert r["state"] == state
                mask = (
                    ("P" if signal and state == "expanding" else "")
                    + ("B" if signal else "")
                    + ("C" if signal and held else "")
                    + ("D" if "P" in p["actions"] else "")
                )
                assert r["mask"] == mask and r["actions"] == (
                    "" if v["cap"] > 0 else mask
                )
                for a in r["actions"]:
                    v[a] = r["value"]
            pairs[group].extend(rows.values())
            check_bias(q)
            check_scores(q, seq, keys, values, truth, rows)
    for group, rows in pairs.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
