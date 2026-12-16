"""Forward-reconstructed warnings, city enumeration and integer subset counts."""

from collections import Counter, defaultdict
from math import comb, prod

import pytest

from tests.analysis.test_city_resale_alarmexit_replay import LAST as PARENT
from tests.analysis.test_city_resale_alarmexit_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_alarmexit_replay import decisions, recreate
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-alarmcohort-20261216-v1.json"
SHA = "75ae1b72bb5e73206d516887cd61eabf6d755f816db4d03c653057f5e7ba4550"


def vote(panel, votes, stage, i, k):
    g = panel[stage]
    c = g["windows"][i]["cities"][k]
    cells = votes[stage]["windows"][i]["cities"]
    signs = c["forecast_sign"]
    values = [signs[a] for a in "LJA"]
    for a in ("L", "T"):
        voters = [cells[j]["forecast_sign"][a] for j in g["groups"]["joint"] if j != k]
        values.append(sum(h for h in (-1, 1) if voters.count(h) * 2 > len(voters)))
    return values


def rebuild(panel, votes, stage, dates, prices):
    g = panel[stage]
    calls, _ = decisions(g, dates, prices, 2)
    old = recreate(g, dates, prices, calls, "B")
    moves = {}
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        used = {k for k, r in old.get(t, {}).items() if "P" in r["actions"]}
        if not used:
            continue
        prices_at = prices[ix(w["reference_month"])]
        for tag in ("primary", "other48", "market16"):
            for h in (-1, 1):
                pool = []
                for k in g["groups"][tag]:
                    f = w["cities"][k]["forecast_pct"]
                    if (
                        min(f["L"] * h, f["A"] * h) > 0
                        and (prices_at[k] - 1000) * h >= 0
                    ):
                        pool.append((k, abs(f["A"]), abs(prices_at[k] - 1000)))
                n = sum(k in used for k, x, y in pool)
                if n == 0:
                    continue
                for k, x, y in pool:
                    flags = "P" if k in used else ""
                    if sum((a, b, j) < (x, y, k) for j, a, b in pool) < n:
                        flags += "B"
                    if sum((b, a, j) < (y, x, k) for j, a, b in pool) < n:
                        flags += "C"
                    prev = g["windows"][i - 1]["cities"][k]
                    r = moves.setdefault(t, {})[k] = {
                        "actions": flags + "D",
                        "flat": y == 0,
                        "prior": prev["forecast_pct"]["L"] * h > 0,
                    }
                    if k in used:
                        start = i + ix(old[t][k]["start"]) - ix(t)
                        r["trajectory"] = [
                            vote(panel, votes, stage, j, k)
                            for j in (start - 1, start, i)
                        ]
                        if stage == "initial":
                            early = panel["revision"]["windows"][i - 1]
                            assert (
                                early["reference_month"] == w["reference_month"]
                                and early["issued_on"] < w["issued_on"]
                            )
                            r["early"] = vote(panel, votes, "revision", i - 1, k)
    return moves


def check_dist(rows, ref, matched):
    groups = defaultdict(list)
    for t, h, r, v in rows:
        key = (t, h, r["flat"], r["prior"]) if matched else (t, h)
        groups[key].append((r, v))
    counts = {0: 1}
    sizes = []
    for group in groups.values():
        n = sum("P" in r["actions"] for r, v in group)
        sizes.append(comb(len(group), n))
        dp = Counter({(0, v): m for v, m in counts.items()})
        for _, gain in group:
            inc = {(j + 1, v + gain): m for (j, v), m in dp.items() if j < n}
            dp.update(inc)
        counts = {v: m for (j, v), m in dp.items() if j == n}
    net = sum(v for t, h, r, v in rows if "P" in r["actions"])
    total = sum(counts.values())
    assert total == prod(sizes) == int(ref["ways"])
    assert ref["observed"] == net
    assert ref["range"] == [min(counts), max(counts)]
    assert ref["at_least"] == pytest.approx(
        sum(m for v, m in counts.items() if v >= net) / total
    )
    assert ref["expected"] == pytest.approx(
        sum(m * v for v, m in counts.items()) / total
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_cohort():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    key = "city-resale-votetwin-20261215-v1.json"
    votes = load(key, doc["inputs"][key])["publication_proxy"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        moves = rebuild(panel, votes, stage, dates, prices)
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        verify_loss(z, g, labels, moves)
        for tag, q in z["signal"].items():
            rows = []
            for w in g["windows"]:
                t = w["origin"]
                for k, r in moves.get(t, {}).items():
                    if k not in g["groups"][tag]:
                        continue
                    h = w["cities"][k]["forecast_sign"]["A"]
                    v = h * labels[t, k]
                    rows.append((t, h, r, int(v < 0) - int(v > 0)))
            check_dist(rows, q["simple"], False)
            check_dist(rows, q["matched"], True)
            for width, name in ((1, "drop_one"), (6, "drop_six")):
                assert q["pressure"][name] == min(
                    sum(
                        v
                        for t, h, r, v in rows
                        if "P" in r["actions"] and not start <= ix(t) < start + width
                    )
                    for start in range(ix("2011-10"), ix("2026-06"))
                )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
