"""Independent settlement, disjoint calendar reconstruction and conditional loss."""

from math import prod
from statistics import mean, median

import pytest

from tests.analysis.test_city_resale_bankfree_replay import LAST as FREE
from tests.analysis.test_city_resale_bankphase_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankphase_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-citydrift-20261216-v1.json"
SHA = "32828c2ce445e4f39d9c7fe4300978795f77aaac631ee70c5b57ff9b1083bb20"


def settle_panel(g, prices):
    group = set(g["groups"]["donors"]) - {"兰州"}
    target = set(g["groups"]["joint"] + g["groups"]["market16"]) - group
    labels, calls, raw, rel = {}, {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        for k, r in w["cities"].items():
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
            calls[t, k] = r["forecast_pct"]["A"]
            raw[t, k] = labels[t, k] - calls[t, k]
        if t >= "2013-05":
            mid = sorted(raw[t, k] for k in group)[17]
            rel.update({(t, k): raw[t, k] - mid for k in target})
    return target, labels, calls, raw, rel


def verify_drift(info, keys, ts, prior, rel, labels, calls, moves):
    pairs = [(t, k) for t in ts for k in keys]
    assert len(pairs) == info["n"]
    for a, r in info["flow"].items():
        ids = [(t, k) for t, k in pairs if a in moves[t][k]["actions"]]
        values = [-sign(calls[i]) * sign(labels[i]) for i in ids]
        assert r == {
            "n": len(ids),
            "saved": values.count(1),
            "lost": values.count(-1),
            "net": sum(values),
            "overlap": sum(
                "P" in prior.get(t, {}).get(k, {}).get("actions", "") for t, k in ids
            ),
        }
    errors = {}
    for weight in (0, 1, 0.5, -0.5):
        losses = {
            (t, k): abs(rel[t, k] - weight * moves[t][k]["offset"]) for t, k in pairs
        }
        errors[weight] = losses
    assert info["mae"] == pytest.approx(
        [mean(seq.values()) for seq in errors.values()], abs=1e-10
    )
    delta = {i: errors[0][i] - errors[0.5][i] for i in pairs}
    phases = [
        mean(v for (t, _), v in delta.items() if (ix(t) + 1) % 6 == a) for a in range(6)
    ]
    leave = [mean(v for (_, k), v in delta.items() if k != city) for city in keys]
    assert info["phase"] == pytest.approx(phases, abs=1e-10)
    assert info["drop"] == pytest.approx([min(leave), max(leave)], abs=1e-10)


def check(g, z, prior, dates, prices, lag):
    target, labels, calls, raw, rel = settle_panel(g, prices)
    timeline = {
        ix(w["origin"]): w["origin"] for w in g["windows"] if w["origin"] >= "2013-05"
    }
    moves, blocks = {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        past = [
            timeline[j]
            for j in sorted(timeline, reverse=True)
            if j + 6 < m and (m - 1 - j) % 6 == 0
        ][:6]
        if len(past) < 6:
            continue
        months = sorted(ix(u) + j for u in past for j in range(1, 7))
        assert months == list(range(m - 36, m))
        assert max(dates[j] for j in months) < w["issued_on"]
        blocks[t] = [u[:7] + "-01" for u in past]
        rows = moves[t] = {}
        for k in target:
            f = calls[t, k]
            votes = []
            for src, s in ((rel, 1), (raw, 1), (rel, -1)):
                votes.append(
                    [
                        i
                        for i, u in enumerate(past)
                        if sign(f) * sign(f + s * src[u, k]) == -1
                    ]
                )
            flags = ""
            for a, j in zip("PBCD", (0, 0, 1, 2), strict=True):
                if len(votes[j]) > 3 and (a == "B" or {0, 1} <= set(votes[j])):
                    flags += a
            rows[k] = {
                "actions": flags,
                "votes": votes,
                "offset": median(rel[u, k] for u in past),
            }
    assert blocks == z["blocks"] and moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for name, q in z["signal"].items():
        for part, info in q["drift"].items():
            ts = [
                t
                for t in moves
                if part == "all"
                or (part == "2019" and t.startswith("2019"))
                or (part == "late" and t >= "2022")
            ]
            verify_drift(
                info,
                target.intersection(g["groups"][name]),
                ts,
                prior,
                rel,
                labels,
                calls,
                moves,
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_citydrift():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    prior = read(FREE)["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        check(
            base[s], doc["publication_proxy"][s], prior[s]["rows"], dates, prices, lag
        )
