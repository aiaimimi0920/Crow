"""Replay prior exchanges using only outcomes already settled at issue."""

from collections import Counter
from datetime import date
from itertools import combinations
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def eligible(start, current, at, cal):
    months = [add_months(start, i) for i in range(1, 7)]
    if months[-1] >= current or any(cal[m][0] >= at for m in months):
        return None
    return months


def settled(months, cal, k):
    return direction((prod(cal[m][1][k] for m in months) - 10**18) / 10**16)


def vote(h, was, other, old_gap, now, peer):
    if was != h or other != -h:
        return ""
    old = old_gap * h
    new = (now - peer) * h
    return (
        ("P" if old < 0 < new and now * h > 0 else "")
        + ("B" if new > 0 else "")
        + ("C" if new > old else "")
        + ("D" if old > 0 > new and now * h < 0 else "")
    )


def compare(now, settled_rows):
    ballots = {k: [] for k in now}
    for a, b in combinations(sorted(now), 2):
        h = now[a][0]
        if h != now[b][0]:
            continue
        for t, cells in reversed(settled_rows):
            if a not in cells or b not in cells or cells[a][0] != h or cells[b][0] != h:
                continue
            if cells[a][2] * cells[b][2] != -1:
                continue
            for k, j in ((a, b), (b, a)):
                x, y = cells[k], cells[j]
                flags = vote(h, x[2], y[2], x[1] - y[1], now[k][1], now[j][1])
                ballots[k].append([j, t, flags])
            break
    return {
        k: {
            "actions": "".join(
                a for a in "PBCD" if 2 * sum(a in f for _, _, f in rows) > len(rows)
            ),
            "ballots": rows,
        }
        for k, rows in ballots.items()
        if rows
    }


def replay(g, local, editions, cal, lag, exclude):
    tape = []
    previous = []
    ledger = {}
    groups = g["groups"]
    for w, ref in zip(g["windows"], local, strict=True):
        t = w["origin"]
        if t != ref["origin"]:
            raise ValueError("different scored origin")
        current = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        sources = editions.get(t, {})
        present = [v for v in ("gj", "close") if v in sources and t[:7] not in exclude]
        events = {}
        if present:
            (src,) = present
            _, vendor, changes = sources[src]
            old = []
            for stamp, name, ver, data in previous:
                if (name, ver) != (src, vendor):
                    continue
                start = date.fromisoformat(stamp).replace(day=1)
                if months := eligible(start, current, at, cal):
                    cells = {
                        k: (h, m, settled(months, cal, k)) for k, (h, m) in data.items()
                    }
                    old.append((stamp, cells))
            now = {
                k: (w["cities"][k]["forecast_sign"]["A"], m)
                for k, m in changes.items()
                if k in ref["rows"]
            }
            if any(not h for h, _ in now.values()):
                raise ValueError("undirected local score")
            for key in ("joint", "market16"):
                subset = {k: v for k, v in now.items() if k in groups[key]}
                for k, info in compare(subset, old).items():
                    events[k] = dict(info, source=src)
            previous.append((t, src, vendor, now))
            if events:
                ledger[t] = events
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": {k: apply(c, events.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, ledger


def breakdown(rows):
    out = {}
    for name in ("gj", "close"):
        base = [r for r in rows if r["source"] == name]
        summary = {}
        for arm in "PBCD":
            used = [r for r in base if arm in r["actions"]]
            support = Counter()
            for r in used:
                support.update({stamp for _, stamp, f in r["ballots"] if arm in f})
            summary[arm] = {
                "n": len(used),
                "net": sum(r["net"] for r in used),
                "support": dict(support),
                "saved": sum(r["net"] == 1 for r in used),
                "wrong": sum(r["net"] == -1 for r in used),
            }
        out[name] = {"eligible": len(base), "arms": summary}
    return out
