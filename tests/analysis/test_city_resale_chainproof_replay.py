"""Independent frozen-input replay for chainproof."""

from collections import defaultdict
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_chainvote_replay import LAST as PARENT
from tests.analysis.test_city_resale_chainvote_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-chainproof-20261216-v1.json"
SHA = "791918e211292dcd475cedf0762eb75e12e43ad942e9b701ebe3b015e5f41a33"


def verify_pairs(sub, q, labels):
    expected = defaultdict(list)
    sides = {"M": {"n": 0, "net": 0}, "Y": {"n": 0, "net": 0}}
    for t, rows in sub.items():

        def net(k, rows=rows, t=t):
            return -sign(rows[k]["a"]) * sign(labels[t, k])

        for k, r in rows.items():
            side = sides[r["evidence"]]
            side["n"] += 1
            side["net"] += net(k)
            if r["evidence"] != "M":
                continue
            for j, b in rows.items():
                if b["evidence"] != "Y" or b["a"] * r["a"] <= 0:
                    continue
                diff = net(k) - net(j)
                bias = abs(b["a"]) - abs(r["a"])
                expected[t].append(
                    [
                        k,
                        j,
                        diff,
                        diff * ((bias > 0) - (bias < 0)),
                        abs(r["quarter"]) > abs(b["quarter"]),
                    ]
                )
    assert sides == q["sides"]
    assert {t: sorted(l) for t, l in expected.items()} == {
        t: sorted(l) for t, l in q["pairs"].items()
    }
    assert len(expected) == q["months"] and sum(map(len, expected.values())) == q["n"]
    assert sum(abs(p[2]) == 2 for v in expected.values() for p in v) == q["split"]
    assert sum(p[4] for v in expected.values() for p in v) == q["stronger"]
    for j, key in ((2, "direct"), (3, "small")):
        if expected:
            assert q[key] == pytest.approx(
                mean(sum(p[j] for p in seq) / len(seq) for seq in expected.values())
            )
        else:
            assert q[key] is None


def reconstruct(g, z, parent, data, prices, dates, lag):
    moves = {}
    labels = {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        block = data.get(w["reference_month"], {})
        for k, c in w["cities"].items():
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            a = c["forecast_pct"]["A"]
            h = sign(a)
            if not block.get(k) or any(
                max(x * h for x in q["joint"]) >= -1e-12 for q in block[k][:2]
            ):
                continue
            ticks = [prices[i][k] for i in range(m - 2, m + 1)]
            monthly = h * (prod(2 * x + h for x in ticks) - 2000**3) < 0
            info = parent.get(t, {}).get(k)
            crosses = info and sign(a + info["shift"]) == -h
            actions = (
                ("PCD" if monthly else "BD") if crosses else ("C" if monthly else "")
            )
            moves.setdefault(t, {})[k] = {
                "actions": actions,
                "a": a,
                "scored": info is not None,
                "quarter": prod(ticks) - 10**9,
                "evidence": "M" if monthly else "Y",
            }
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for name, q in z["signal"].items():
        keys = g["groups"][name]
        for part, v in q["comparison"].items():
            for kind, r in v.items():
                sub = defaultdict(dict)
                for t, rows in moves.items():
                    if part == "outside" and abs(ix(t) - ix("2020-12")) < 6:
                        continue
                    for k, u in rows.items():
                        if k not in keys or (
                            part == "no_pair" and k in ("武汉", "宜昌")
                        ):
                            continue
                        if (
                            kind == "scored"
                            and not u["scored"]
                            or kind == "cross"
                            and "D" not in u["actions"]
                        ):
                            continue
                        sub[t][k] = u
                verify_pairs(sub, r, labels)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_chainproof():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    data = read("city-resale-chainbox-20261216-v1.json")["log_bounds"]
    prior = read(PARENT)["publication_proxy"]
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        reconstruct(
            base[s],
            doc["publication_proxy"][s],
            prior[s]["rows"],
            data,
            prices,
            dates,
            lag,
        )
