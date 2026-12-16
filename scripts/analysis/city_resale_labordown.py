"""Test the opposite direction on the identical releases, with an always-down control."""

from collections import Counter

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_labor import assess, qualify
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthrate import capped
from .city_resale_turnfern import settle
from .city_resale_whmix import month


def flags(large, migrant):
    worse = max(large, migrant) > 0
    return (
        ("P" if worse and min(large, migrant) >= 0 else "")
        + "B"
        + ("C" if worse else "")
        + ("D" if min(large, migrant) > 0 else "")
    )


def plan(tape, stage, timeline, caps):
    times = {}
    rows = []
    for t, issued, cells in tape:
        if t not in timeline:
            continue
        info = timeline[t]
        if info["available"] >= issued or info["period"] not in (
            month(t, -1),
            month(t, -2),
        ):
            raise ValueError("unavailable release")
        actions = flags(info["large"], info["migrant"])
        times[t] = {**info, "actions": actions}
        for k, v in sorted(cells.items()):
            cap = caps[t, k]
            if direction(cap) <= 0:
                continue
            if direction(-cap / 2) != -1:
                raise ValueError("lost coverage")
            rows.append(
                {
                    "origin": t,
                    "city": k,
                    "month": month(t, -2 if stage == "initial" else -1),
                    "issued": issued,
                    "stage": stage,
                    "h": 1,
                    "cap": cap,
                    "R": v["R"],
                    "value": -cap / 2,
                    "actions": actions,
                }
            )
    if times.keys() != timeline.keys():
        raise ValueError("missing issue")
    return times, rows


def opportunity(times, keys, caps, targets):
    table = Counter(
        (direction(caps[t, k]), direction(targets[t, k][0]))
        for t in times
        for k in keys
    )
    return {
        "n": table.total(),
        "confusion": [[table[h, y] for y in (-1, 0, 1)] for h in (-1, 0, 1)],
        "hits": sum(table[h, h] for h in (-1, 0, 1)),
        "down": sum(table[h, -1] for h in (-1, 0, 1)),
    }


def replay(panel, old, cal, prior, span, mirror):
    results = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        caps = capped(tape, g["groups"], span[s], mirror[s])
        z = results[s] = {"checks": {"independent": False}}
        for clock in ("archive", "published"):
            prev = prior[s][clock]
            times, rows = plan(tape, s, prev["timeline"], caps)
            targets = labels(g["windows"], cal)
            settle(rows, targets, cal)
            for r in rows:
                y = r["y"] = targets[r["origin"], r["city"]][0]
                loss = abs(y - r["cap"])
                r.update(
                    delta=abs(y - r["value"]) - loss, half=abs(-r["value"] - y) - loss
                )
            p = z[clock] = {"timeline": times}
            for a in GROUPS:
                keys = g["groups"][a]
                part = [r for r in rows if r["city"] in keys]
                q = p[a] = assess(tape, part, times, prev[a])
                q["opportunity"] = opportunity(times, keys, caps, targets)
    for clock in ("archive", "published"):
        for a in GROUPS:
            pair = dedup(
                [r for z in results.values() for r in z[clock][a]["ledger"]], "P"
            )
            for z in results.values():
                q = z[clock][a]
                q["paired"] = pair
                if clock == "archive":
                    z["checks"][a] = qualify(q)
    return results
