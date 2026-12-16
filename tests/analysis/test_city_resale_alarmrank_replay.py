"""Recompute ranks by bisection and decisions by pairwise comparisons."""

from bisect import bisect_left, bisect_right
from math import prod

import pytest

from tests.analysis.test_city_resale_alarmexit_replay import decisions, recreate
from tests.analysis.test_city_resale_alarmquota_replay import LAST as PARENT
from tests.analysis.test_city_resale_alarmquota_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_rankrepair_replay import LAST, SHA


def simulate(g, alerts, prices, width):
    moves = {}
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        alarm = {k for k, q in alerts.get(t, {}).items() if "P" in q["actions"]}
        if not alarm:
            continue
        prices_at = prices[ix(w["reference_month"])]
        batch = moves[t] = {k: {"actions": "PBCD", "old": True} for k in alarm}
        if i < 19 + width:
            continue
        for sign in (-1, 1):
            ranks = {}
            for k, c in w["cities"].items():
                f = c["forecast_pct"]
                if (
                    min(sign * f["A"], sign * f["L"]) <= 0
                    or sign * (prices_at[k] - 1000) < 0
                ):
                    continue
                prev = sorted(
                    abs(q["cities"][k]["forecast_pct"]["A"])
                    for q in g["windows"][i - width : i]
                )
                x = abs(f["A"])
                ranks[k] = [x, bisect_left(prev, x) + bisect_right(prev, x)]
            for k, (x, v) in ranks.items():
                peers = set(g["groups"]["donors"]).intersection(ranks) - {k}
                n = len(peers & alarm)
                if n == 0:
                    continue
                a = sum(ranks[j][0] < x for j in peers) < n
                b = sum(ranks[j][1] < v for j in peers) < n
                if k not in alarm and not (a or b):
                    continue
                flags = (
                    "PBCD" if k in alarm else "PCD" if a and b else "D" if a else "P"
                )
                limits = [sorted(ranks[j][p] for j in peers)[n - 1] for p in (0, 1)]
                batch[k] = {
                    "actions": flags,
                    "old": k in alarm,
                    "value": x,
                    "rank": v,
                    "raw": limits[0],
                    "bound": limits[1],
                }
    return moves


def check_extras(g, z, moves, labels, prices, first):
    for tag, q in z["signal"].items():
        keys = g["groups"][tag]
        for mode, stats in (("all", q["all"]), ("common", q["common"])):
            start = 79 if mode == "common" else 0 if tag == "primary" else 19
            ws = g["windows"][start:]
            for a, r in stats.items():
                series = [0] * len(ws)
                count = adverse = delta = 0
                for j, w in enumerate(ws):
                    t = w["origin"]
                    for k, v in moves.get(t, {}).items():
                        if k not in keys or v["old"]:
                            continue
                        if a == "strict":
                            use = v["rank"] < v["bound"]
                        elif a == "tied":
                            use = v["rank"] == v["bound"]
                        else:
                            use = a in v["actions"]
                        if not use:
                            continue
                        count += 1
                        x = w["cities"][k]["forecast_pct"]["A"]
                        y = labels[t, k]
                        gain = int(x * y < 0) - int(x * y > 0)
                        series[j] += gain
                        h = 1 if x > 0 else -1
                        val = (
                            prod(2 * prices[ix(t) + m][k] + h for m in range(1, 7))
                            - 2000**6
                        )
                        adverse += int(val * h < 0) - int(val * h > 0)
                        delta += abs(y + x / 2) - abs(y - x)
                        if first is not None and mode == "all" and len(a) == 1:
                            first.setdefault((tag, a), {}).setdefault(
                                (k, w["reference_month"]), gain
                            )
                assert [r[b] for b in ("net", "n", "recent", "adverse")] == [
                    sum(series),
                    count,
                    sum(series[-70:]),
                    adverse,
                ]
                assert r["mae_change_pp"] == pytest.approx(
                    delta / (len(keys) * len(ws)), abs=1e-10
                )
                padded = [0] * 6 + series + [0] * 6
                assert r["drop_six"] == sum(series) - max(
                    sum(padded[j : j + 6]) for j in range(len(padded) - 5)
                )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_local_ranks():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    first = {}
    for s in ("revision", "initial"):
        g = panel[s]
        labels = outcomes(s, g, prices, dates)
        calls, _ = decisions(g, dates, prices, 2)
        alerts = recreate(g, dates, prices, calls, "B")
        z = doc["publication_proxy"][s]
        for width, ref in ((12, z["12"]), (36, z), (60, z["60"])):
            moves = simulate(g, alerts, prices, width)
            assert moves == ref["rows"]
            verify_stats(ref, g, labels, moves)
            check_extras(g, ref, moves, labels, prices, first if width == 36 else None)
            if width == 36:
                verify_loss(ref, g, labels, moves)
    for tag, q in doc["first_print"].items():
        for arm, v in q.items():
            seq = first.get((tag, arm), {})
            assert v == {"n": len(seq), "net": sum(seq.values())}
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
