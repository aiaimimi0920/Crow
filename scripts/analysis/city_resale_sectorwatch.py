"""A disclosure resumption is not a measured change in the sector's index."""

from collections import Counter, defaultdict

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_labor import assess, qualify
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthrate import capped
from .city_resale_turnfern import settle
from .city_resale_whmix import month

KNOWN = {"2020-08", "2021-06"}
CLOCKS = ("paired", "published", "strict")


def signal(t, issued, book, clock):
    m, p = month(t, -1), month(t, -2)
    if m not in book or p not in book:
        return None
    prev, now = book[p], book[m]
    at = max(prev[clock], now[clock])
    if at >= issued:
        return None
    onset = now["below"] and not prev["below"]
    growth = now["orders"] > 500
    flags = (
        ("P" if onset and growth else "")
        + ("B" if onset else "")
        + ("C" if now["below"] else "")
        + ("D" if growth else "")
    )
    return {
        "month": m,
        "available": at,
        "previous": prev["below"],
        "below": now["below"],
        "orders": now["orders"],
        "actions": flags,
    }


def plan(tape, stage, book, clock, caps):
    times = {}
    rows = []
    for t, issued, cells in tape:
        info = signal(t, issued, book, clock)
        if info is None:
            continue
        times[t] = info
        for k, v in sorted(cells.items()):
            cap = caps[t, k]
            if direction(cap) <= 0:
                continue
            if direction(-cap / 2) != -1:
                raise ValueError("lost direction")
            rows.append(
                {
                    "city": k,
                    "origin": t,
                    "issued": issued,
                    "month": month(t, -2 if stage == "initial" else -1),
                    "stage": stage,
                    "cap": cap,
                    "R": v["R"],
                    "h": 1,
                    "value": -cap / 2,
                    "actions": info["actions"],
                }
            )
    return times, rows


def rotations(times, gains):
    years = defaultdict(list)
    for t in sorted(times):
        years[t[:4]].append(t)
    distribution = Counter({0: 1})
    observed = 0
    for dates in years.values():
        n = len(dates)
        slots = [i for i, t in enumerate(dates) if "P" in times[t]["actions"]]
        if not slots:
            continue
        observed += sum(gains[dates[i]] for i in slots)
        offsets = Counter(
            sum(gains[dates[(i + d) % n]] for i in slots) for d in range(n)
        )
        result = Counter()
        for a, m in distribution.items():
            for b, count in offsets.items():
                result[a + b] += m * count
        distribution = result
    return {
        "net": observed,
        "total": distribution.total(),
        "ge": sum(count for v, count in distribution.items() if v >= observed),
        "distribution": {str(a): b for a, b in sorted(distribution.items())},
    }


def diagnostics(q, times):
    gains = q["timing"]["months"]
    q["rotations"] = rotations(times, gains)
    q["unknown_net"] = sum(
        v for t, v in gains.items() if t[:7] not in KNOWN and "P" in times[t]["actions"]
    )
    q["alerts"] = {
        t: [sum(r["origin"] == t for r in q["ledger"]), v]
        for t, v in gains.items()
        if "P" in times[t]["actions"]
    }


def replay(panel, old, cal, base, book, span, mirror):
    results = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        caps = capped(tape, g["groups"], span[s], mirror[s])
        if any(signal(t, d, book, "retrieved") for t, d, _ in tape):
            raise ValueError("review actual availability")
        z = results[s] = {"checks": {"independent": False}}
        drafts = {clock: plan(tape, s, book, clock, caps) for clock in CLOCKS}
        targets = labels(g["windows"], cal)
        for clock, (times, rows) in drafts.items():
            settle(rows, targets, cal)
            for r in rows:
                y = r["y"] = targets[r["origin"], r["city"]][0]
                loss = abs(y - r["cap"])
                r.update(
                    delta=abs(r["value"] - y) - loss, half=abs(-r["value"] - y) - loss
                )
            entry = z[clock] = {"timeline": times}
            for a in GROUPS:
                part = [r for r in rows if r["city"] in g["groups"][a]]
                q = entry[a] = assess(tape, part, times, base[s]["archive"][a])
                diagnostics(q, times)
    for a in GROUPS:
        for clock in CLOCKS:
            pair = dedup(
                [r for z in results.values() for r in z[clock][a]["ledger"]], "P"
            )
            for z in results.values():
                z[clock][a]["paired"] = pair
        for z in results.values():
            q = z["paired"][a]
            z["checks"][a] = (
                qualify(q)
                and q["unknown_net"] > 0
                and z["strict"][a]["timing"]["P"]["net"] >= 0
            )
    return results
