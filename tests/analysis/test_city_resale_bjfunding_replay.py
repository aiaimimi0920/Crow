"""Forward-assign article dates and independently score every vote using subset DP."""

from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import date, timedelta

import pytest

from tests.analysis.test_city_resale_bjfunding_source import DIGEST, SHEET, sources
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_rankrepair_replay import LAST as PARENT
from tests.analysis.test_city_resale_rankrepair_replay import SHA as PARENT_SHA

LAST = "city-resale-bjfunding-20261216-v1.json"
SHA = "8fade1448feae553821dd9af3a1f4973a54bc562378799410fe47441f7ed5c09"


def count(seq):
    dist = Counter({(0, 0): 1})
    n = plus = correct = baseline = up = down = 0
    for v, h, y in seq:
        n += 1
        plus += int(v > 0)
        correct += int(v == y)
        baseline += int(h == y)
        up += int(y > 0)
        down += int(y < 0)
        record = Counter()
        for (u, p), ways in dist.items():
            record[u + 1, p + int(y == 1)] += ways
            record[u, p + int(y == -1)] += ways
        dist = record
    return {
        "n": n,
        "up": plus,
        "hits": correct,
        "baseline": baseline,
        "always_up": up,
        "always_down": down,
        "at_least": sum(m for (u, p), m in dist.items() if u == plus and p >= correct),
        "total": sum(m for (u, p), m in dist.items() if u == plus),
    }


def verify(g, labels, table, mode, z):
    days = [date.fromisoformat(w["issued_on"]) for w in g["windows"]]
    periods = [ix(w["origin"]) for w in g["windows"]]
    speed = defaultdict(list)
    volumes = {}
    for k, r in table.items():
        d = date.fromisoformat(r["published"]) + timedelta(
            days=7 if mode == "delay" else 0
        )
        if "speed" in r:
            speed[bisect_right(days, d)].append((r["published"], k, r["speed"][0]))
        if "volume" in r:
            m, n, kind, _ = r["volume"]
            i = periods.index(ix(m) + 1)
            state = (
                "early"
                if ix(r["published"]) == ix(m)
                else "late"
                if d >= days[i]
                else "used"
            )
            volumes[i] = (state, k, 1 if n > 0 else -1, kind)
    last = []
    moves = {}
    evidence = {}
    seq = {a: [] for a in "PBCD"}
    for i, w in enumerate(g["windows"]):
        if i not in speed and i not in volumes:
            continue
        t = w["origin"]
        reports = sorted(speed[i])
        different = len({day for day, k, h in reports})
        readings = [h for day, k, h in reports]
        conflict = bool(readings and max(readings) != min(readings))
        s = readings[0] if readings and not conflict else 0
        state, k, v, kind = volumes.get(i, ("absent", None, 0, None))
        if state != "used":
            k = None
            v = 0
        b = v if kind == "home" else 0
        use = s
        if mode == "two" and different < 2:
            use = 0
        if mode == "turn" and (not last or last[-1][1] != -s or i - last[-1][0] > 6):
            use = 0
        if s:
            last.append((i, s))
        q = {"P": use, "B": b, "C": v if v == use else 0, "D": v}
        evidence[t] = {
            "reports": [key for _, key, _ in reports],
            "days": different,
            "conflict": conflict,
            "speed": s,
            "volume": v,
            "home": b,
            "source": k,
            "status": state,
            "votes": q,
        }
        f = w["cities"]["北京"]["forecast_pct"]["A"]
        h = int(f > 0) - int(f < 0)
        y = labels[t, "北京"]
        if not h or not any(q.values()):
            continue
        flags = ""
        for a, val in q.items():
            if val != 0:
                seq[a].append((val, h, int(y > 0) - int(y < 0)))
            if val == -h:
                flags += a
        moves[t] = {"北京": {"actions": flags, "votes": q}}
    assert evidence == z["evidence"]
    assert {a: count(v) for a, v in seq.items()} == z["allocation"]
    assert moves == z["rows"]
    assert z["opposed"] == [
        t for t, r in evidence.items() if r["speed"] * r["volume"] == -1
    ]
    verify_stats(z, g, labels, moves)
    if mode == "public":
        verify_loss(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_local_funding():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["sources"][SHEET] == DIGEST
    panel, dates, prices = context(doc)
    table = sources()
    for s, g in panel.items():
        labels = outcomes(s, g, prices, dates)
        assert max(w["issued_on"] for w in g["windows"]) < min(
            r["retrieved"][:10] for r in table.values()
        )
        z = doc["publication_proxy"][s]
        for mode in ("public", "delay", "turn", "two"):
            verify(g, labels, table, mode, z if mode == "public" else z[mode])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
