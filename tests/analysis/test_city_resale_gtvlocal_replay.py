"""Countercheck by integer-month lookup with exact one-sided price bounds."""

from datetime import date, timedelta
from math import prod

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sheet,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_gtvearly_replay import LAST as PARENT
from tests.analysis.test_city_resale_gtvearly_replay import SHA as PARENT_SHA

LAST = "city-resale-gtvlocal-20261216-v1.json"
SHA = "2713d666ece2881f419eb1a1a680e29ab4461a9786045c3ba768f7769363faaa"


def releases(g, data, delay):
    result = {}
    for q, r in data.items():
        seen = date.fromisoformat(r["listed"][:10]) + timedelta(days=delay)
        t = min(
            w["origin"]
            for w in g["windows"]
            if date.fromisoformat(w["issued_on"]) > seen
        )
        a, b = (
            sign(r["values"][k][0] - r["values"][k][1]) for k in ("network", "lianjia")
        )
        result[t] = [str(seen), q, a if a == b else 0]
    assert len(result) == 16
    return result


def candidates(w, groups, prices, dates, m):
    last = max(i for i, d in dates.items() if d <= w["issued_on"])
    assert last == ix(w["reference_month"])
    if last < m or any(i not in prices for i in range(m - 2, last + 1)):
        return {}

    def follows(k, end, s, margin):
        ticks = [prices[i].get(k) for i in range(m - 2, end + 1)]
        return (
            all(ticks)
            and s * (prod(2 * x - s * margin for x in ticks) - 2000 ** len(ticks)) > 0
        )

    out = {}
    for name in ("other48", "market16"):
        peers = groups[name]
        if not all(k in prices[j] for k in peers for j in range(m - 2, m + 1)):
            continue
        target = (
            groups["other48"]
            if name == "market16"
            else groups["primary"] + groups["market16"]
        )
        for s in (1, -1):
            for margin in (0, 1):
                if sum(follows(k, m, -s, margin) for k in peers) <= len(peers) // 2:
                    continue
                for k in target:
                    if (
                        k not in w["cities"]
                        or s * w["cities"][k]["forecast_pct"]["A"] >= 0
                    ):
                        continue
                    if follows(k, m, s, margin) and follows(k, last, s, margin):
                        out[k] = (s, margin)
    return out


def reconstruct(g, dates, prices, reports):
    moves = {}
    for w in g["windows"]:
        t = w["origin"]
        rows = {}
        if t in reports:
            _, q, vote = reports[t]
            m = int(q[:4]) * 12 + 3 * int(q[-1]) - 1
            for k, (s, strong) in candidates(w, g["groups"], prices, dates, m).items():
                rows[k] = {"actions": ("PBC" if strong else "PB") if s == vote else "B"}
        if int(t[5:7]) % 3 == 0:
            for k in candidates(w, g["groups"], prices, dates, ix(t) - 3):
                rows.setdefault(k, {"actions": ""})["actions"] += "D"
        if rows:
            moves[t] = rows
    return moves


def compare(g, z, labels, moves, reports):
    def check(sample, r):
        assert len(sample) == r["n"]
        assert sum(-sign(f * y) for f, y in sample) == r["net"]
        assert sum(abs(y + f / 2) - abs(y - f) for f, y in sample) == pytest.approx(
            r["sum"], abs=1e-8
        )

    months = sorted(reports)
    votes = [reports[t][-1] for t in months]
    by_t = {w["origin"]: w["cities"] for w in g["windows"]}
    for key, rec in z["signal"].items():
        cases = [
            (t, k, row["actions"], (by_t[t][k]["forecast_pct"]["A"], labels[t, k]))
            for t, rows in moves.items()
            for k, row in rows.items()
            if k in g["groups"][key]
            and (key == "primary" or t >= g["windows"][19]["origin"])
        ]
        for a in "PBCD":
            check(
                [p for t, k, f, p in cases if a in f and k != "北京"],
                rec["exclude_beijing"][a],
            )
            check(
                [p for t, k, f, p in cases if a in f and not t.startswith("2022")],
                rec["exclude_2022"][a],
            )
        for i in range(2):
            check(
                [p for t, k, f, p in cases if "D" in f and int(t >= "2022") == i],
                rec["fixed"][i],
            )
        assert len(rec["rotations"]) == len(votes)
        for j, r in enumerate(rec["rotations"]):
            sequence = dict(zip(months, votes[-j:] + votes[:-j], strict=True))
            check([p for t, k, f, p in cases if "B" in f and sequence[t] * p[0] < 0], r)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_gtvlocal():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    data = sheet(doc)["quarters"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        current = doc["publication_proxy"][stage]
        for delay, z in ((0, current), (7, current["delay"])):
            reports = releases(g, data, delay)
            assert reports == z["reports"]
            moves = reconstruct(g, dates, prices, reports)
            assert moves == z["rows"]
            compare(g, z, labels, moves, reports)
            verify_stats(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
