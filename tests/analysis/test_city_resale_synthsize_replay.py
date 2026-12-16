"""Direct replay with the nine published segment sources and the independent cap ledger."""

from collections import Counter, defaultdict
from decimal import Decimal
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_chainbox_replay import LAST as BOX
from tests.analysis.test_city_resale_chainbox_replay import SHA as BOX_SHA
from tests.analysis.test_city_resale_chainbox_replay import vote
from tests.analysis.test_city_resale_dipcap_replay import MIRROR
from tests.analysis.test_city_resale_dipcap_replay import PARENT as SPAN
from tests.analysis.test_city_resale_pathlocal_replay import sizes
from tests.analysis.test_city_resale_synthgap_replay import LAST as GAP
from tests.analysis.test_city_resale_synthgap_replay import outside
from tests.analysis.test_city_resale_synthturn_replay import LAST as PARENT
from tests.analysis.test_city_resale_synthturn_replay import SHA as PARENT_SHA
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

LAST = "city-resale-synthsize-20261216-v1.json"
SHA = "b4078b9b145e68941eb4ba83f3e35e93e1e2d3f43db86ade933011f9516fa936"


def segment(a, gap, bands, fs, s, dates):
    t, k, d = a["origin"], a["city"], a["h"]
    m = ix(a["month"])
    times = range(m - 2, m + 1)
    assert all(dates[j] <= a["issued"] for j in times)
    keys = {k}.union(*(z["weights"] for z in gap["folds"].values()))
    if any(bands[j][u] is None for u in keys for j in times):
        return None, "B" if d < 0 else ""

    def gain(city, b, shift):
        return (
            prod(
                (Decimal(int(bands[j][city][b])) + Decimal(shift) / 2) / 1000
                for j in times
            )
            * 100
            - 100
        )

    data = {}
    for name, z in gap["folds"].items():
        weights = z["weights"]

        def estimate(b, shift, weights=weights):
            delta = sum(
                w * (round(Decimal(str(fs[s, t, j]["R"])), 12) - gain(j, b, -shift))
                for j, w in weights.items()
            )
            return float(
                (delta + sum(weights.values()) * gain(k, b, shift))
                / sum(weights.values())
            )

        data[name] = [[estimate(b, 0), estimate(b, d)] for b in range(3)]
    raw, stress = [
        max(d * x[i] for rows in data.values() for x in rows) < 0 for i in range(2)
    ]
    flags = (
        ("P" if d < 0 and raw else "")
        + ("B" if d < 0 else "")
        + ("C" if raw else "")
        + ("D" if d < 0 and stress else "")
    )
    return data, flags


def check_results(q, values, keys, seq, rows, truth):
    cells = [(t, k) for t in seq for k in keys]
    assert len(cells) == q["n"]
    for a, v in q["scores"].items():
        data = [(values[j][a], truth[j]) for j in cells]
        assert v["hits"] == sum(sign(x) == sign(y) for x, y in data)
        assert v["coverage"] == sum(bool(sign(x)) for x, y in data)
        assert v["mae"] == pytest.approx(
            fsum(abs(x - y) for x, y in data) / len(data), abs=1e-10
        )
    part = [r for (t, k), r in rows.items() if t in seq and k in keys]
    for a in "PBCD":
        active = [r for r in part if a in r["actions"]]
        z = q["stats"][a]
        assert z["joint"] == Counter(r["joint"] for r in active)
        assert z["overlap"] == sum(r["overlap"] and a in r["mask"] for r in part)
        assert z["same"] == pytest.approx(fsum(r["half"] for r in active))
        assert z["reverse"] == pytest.approx(fsum(r["reverse"] for r in active))
        if "audit" not in q:
            continue
        v = q["audit"][a]
        assert v["net"] == sum(r["net"] for r in active)
        assert v["n"] == len(active)
        assert v["adverse"] == sum(r["adverse"] for r in active)
        assert v["early"] == sum(r["net"] for r in active if r["origin"] < seq[-5])
        assert v["drop_city"] == min(
            [v["net"]] + [sum(r["net"] for r in active if r["city"] != j) for j in keys]
        )
        assert v["drop_six"] == min(
            [v["net"]]
            + [
                sum(
                    r["net"] for r in active if not start <= ix(r["origin"]) < start + 6
                )
                for start in range(ix(seq[0]) - 5, ix(seq[-1]) + 1)
            ]
        )


def cases(r, a, b, v, fs, s, bands, dates, truth, bounds):
    t, k = r["origin"], r["city"]
    for j in ("city", "origin", "month", "issued", "stage", "net", "adverse", "R", "h"):
        assert r[j] == a[j] == b[j]
    data, mask = segment(a, b, bands, fs, s, dates)
    assert r["values"] == data and r["mask"] == mask
    assert r["cap"] == v["cap"]
    assert r["overlap"] == (v["cap"] * v["R"] < 0)
    assert r["actions"] == ("" if r["overlap"] else mask)
    y = truth[t, k]
    for j, z in (("half", v["R"] / 2), ("reverse", -v["cap"]), ("delta", -v["R"] / 2)):
        assert r[j] == pytest.approx(abs(y - z) - abs(y - v["cap"]), abs=1e-10)
    window = bounds[ix(t) + 6][k]
    label = "conflict"
    if window:
        value = vote(window[2]["joint"]) * r["h"]
        label = {1: "lost", 0: "uncertain", -1: "saved"}[value]
    assert r["joint"] == label
    for arm in mask:
        v[arm] = -v["R"] / 2


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthsize():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA and doc["inputs"][BOX] == BOX_SHA

    def read(path):
        return load(path, doc["inputs"][path])

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER)["publication_proxy"])
    bands = sizes(read, dates)
    bounds = {ix(t): v for t, v in read(BOX)["log_bounds"].items()}
    parent, gap, span, mirror = [
        read(k)["publication_proxy"] for k in (PARENT, GAP, SPAN, MIRROR)
    ]
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        for group in GROUPS:
            keys = g["groups"][group]
            q = results[s][group]
            seq = [w["origin"] for w in g["windows"] if keys[0] in w["cities"]]
            flipped = {
                (r["origin"], r["city"])
                for r in mirror[s][group]["ledger"]
                if "F" in r["actions"]
            }
            limits = {
                (r["origin"], r["city"]): r["fit"]["value"]
                for r in span[s][group]["ledger"]
            }
            values = {}
            for t in seq:
                for k in keys:
                    v = fs[s, t, k].copy()
                    f = v["R"]
                    bound = limits.get((t, k))
                    cap = (
                        -f / 2
                        if (t, k) in flipped
                        else sign(f) * min(abs(f), bound)
                        if bound is not None and bound > 0
                        else f
                    )
                    v.update(dict.fromkeys("PBCD", cap))
                    v["cap"] = cap
                    values[t, k] = v
            expected = [
                (a, b)
                for a, b in zip(
                    parent[s][group]["ledger"], gap[s][group]["ledger"], strict=True
                )
                if "P" in a["actions"]
            ]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            for r, (a, b) in zip(q["ledger"], expected, strict=True):
                cases(
                    r,
                    a,
                    b,
                    values[r["origin"], r["city"]],
                    fs,
                    s,
                    bands,
                    dates,
                    truth,
                    bounds,
                )
            pairs[group].extend(rows.values())
            for tag, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
                ("outside", [t for t in seq if outside(t)]),
            ):
                check_results(q[tag], values, keys, batch, rows, truth)
            check_results(
                q["other"], values, [k for k in keys if k != "北京"], seq, rows, truth
            )
    for group, z in pairs.items():
        for g in results.values():
            assert g[group]["paired"] == combine(z)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
