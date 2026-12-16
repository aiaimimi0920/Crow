"""Independently enumerate allowed completions, dated calls and peer outcomes."""

from collections import Counter
from datetime import date
from itertools import product
from math import prod

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_gzshare_source import DIGEST, SHEET, months
from tests.analysis.test_city_resale_postrecord_replay import LAST as PARENT
from tests.analysis.test_city_resale_postrecord_replay import SHA as PARENT_SHA

LAST = "city-resale-gzshare-20261216-v1.json"
SHA = "44cfc7760a00155ddcc5da515acfbb98f9d61ee789d664f4ab5e4f6ff49e9972"


def decide(r):
    a, b, c, d = r["shares"]
    x = "B" if b == c == d == "+" else ""
    if x and a == "-":
        x = "P" + x
    if r["bp"]:
        n, s = r["bp"]
        if min(2 * s + i for i in (-1, 1)) > max(2 * n + i for i in (-1, 1)):
            x += "C"
        if n > 0:
            x += "D"
    return x


def rebuild(g, dates, prices, lag, loose, table):
    moves = {}
    peers = {}
    for w in g["windows"]:
        t = w["origin"]
        if not "2022-05" <= t[:7] <= "2026-04":
            continue
        last = max(i for i, d in dates.items() if d <= w["issued_on"])
        down = {
            k
            for k, c in w["cities"].items()
            if c["forecast_pct"]["A"] < 0 and prices[last][k] < 1000
        }
        if "广州" not in down:
            continue
        peers[t] = down - {"广州"}
        end = date.fromisoformat(t).replace(day=1)
        m = str(date.fromordinal(end.toordinal() - 1))[:7]
        z = {"month": m, "actions": "", "source": "absent"}
        moves[t] = {"广州": z}
        if m not in table:
            continue
        r = table[m]
        elapsed = date.fromisoformat(w["issued_on"]) - date.fromisoformat(
            r["published"]
        )
        if elapsed.days <= lag:
            z["source"] = "late"
        elif not (loose or r["explicit"]):
            z["source"] = "window"
        else:
            z.update(source="used", shares=r["shares"], bp=r["bp"], actions=decide(r))
    return {t: v["广州"] for t, v in moves.items()}, peers


def check_bounds(rows, net, arm, all_months):
    count = lo = hi = 0
    for t, r in rows.items():
        if not all_months and "shares" not in r:
            continue
        vals = {
            net[t] if arm in decide({"shares": "".join(q), "bp": None}) else 0
            for q in product(
                *["-0+" if c == "?" else c for c in r.get("shares", "????")]
            )
        }
        lo += min(vals)
        hi += max(vals)
        count += int(len(vals) > 1)
    assert all(net.values())
    return {"uncertain": count, "net": [lo, hi]}


def audit(z, rows, peers, g, labels, prices):
    ref = z["share_audit"]
    net = {t: int(labels[t, "广州"] > 0) - int(labels[t, "广州"] < 0) for t in rows}
    assert ref["sources"] == dict(Counter(r["source"] for r in rows.values()))
    for a in "PB":
        events = sorted(t for t, r in rows.items() if a in r["actions"])
        info = ref[a]
        assert info["partial"] == check_bounds(rows, net, a, False)
        assert info["missing"] == check_bounds(rows, net, a, True)
        counts = {}
        years = Counter()
        spaced = robust = 0
        last = -99
        for t in events:
            years[t[:4]] += net[t]
            if ix(t) - last >= 6:
                spaced += net[t]
                last = ix(t)
            v = prod(2 * prices[ix(t) + j]["广州"] - 1 for j in range(1, 7))
            robust += int(v > 2000**6) - int(v < 2000**6)
            counts[t] = {}
            for k in ("primary", "other48", "market16"):
                ys = [labels[t, c] for c in peers[t].intersection(g["groups"][k])]
                counts[t][k] = [
                    sum(y < 0 for y in ys),
                    ys.count(0),
                    sum(y > 0 for y in ys),
                ]
        assert counts == info["placebo"]
        base = z["audit"]["other48"][a]
        assert base["spaced"] == spaced
        assert base["adverse"] == robust
        assert base["drop_year"] == sum(years.values()) - max([0, *years.values()])
        for name, subset in [
            (
                "pre_discovery",
                [t for t in events if not "2025-12" <= t[:7] <= "2026-02"],
            ),
            ("volume_up", [t for t in events if "D" in rows[t]["actions"]]),
        ]:
            assert info[name]["n"] == len(subset)
            assert info[name]["net"] == sum(net[t] for t in subset)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_gzshare():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["sources"][SHEET] == DIGEST
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for key, lag, loose in [
            (None, 0, False),
            ("delayed", 7, False),
            ("expanded", 0, True),
            ("expanded_delayed", 7, True),
        ]:
            v = z[key] if key else z
            rows, peers = rebuild(g, dates, prices, lag, loose, months())
            moves = {t: {"广州": r} for t, r in rows.items()}
            assert moves == v["rows"]
            verify_stats(v, g, labels, moves)
            audit(v, rows, peers, g, labels, prices)
            if not key:
                verify_loss(v, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
