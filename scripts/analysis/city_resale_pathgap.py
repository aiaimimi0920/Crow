"""Replay old split pairs with no turnover requirement or outcome-selected entry."""

from collections import Counter, defaultdict, deque
from datetime import date
from itertools import combinations

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathswap import eligible, settled
from .city_resale_votetwin import CLOCK


def learn(memory, t, cells, outcomes):
    for k, j in combinations(sorted(cells), 2):
        h, x = cells[k]
        other, y = cells[j]
        if h == other and outcomes[k] * outcomes[j] == -1:
            memory[h, k, j] = (t, outcomes[k] == h, x, y)
            memory[h, j, k] = (t, outcomes[j] == h, y, x)


def choose(now, memory, k):
    h, m = now[k]
    tally = Counter()
    eligible_n = 0
    support = []
    for j in sorted(now):
        if now[j][0] != h or (h, k, j) not in memory:
            continue
        eligible_n += 1
        t, correct, x, y = memory[h, k, j]
        n = now[j][1]
        if m >= n:
            continue
        if not correct:
            tally["D"] += 1
            continue
        tally["C"] += 1
        if x > y:
            tally["B"] += 1
            if m < y and n > x:
                tally["P"] += 1
                support.append([j, t])
    if not eligible_n:
        return None
    return {
        "actions": "".join(a for a in "PBCD" if tally[a] * 2 > eligible_n),
        "n": eligible_n,
        "votes": [tally[a] for a in "PBCD"],
        "support": support,
    }


def replay(g, local, cal, lag):
    tape = []
    pending = deque()
    memory = {}
    ballots = {}
    for w, r in zip(g["windows"], local, strict=True):
        current = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        t = w["origin"]
        if t != r["origin"]:
            raise ValueError("unmatched scoring month")
        while pending:
            stamp, pools = pending[0]
            m = date.fromisoformat(stamp).replace(day=1)
            months = eligible(m, current, at, cal)
            if not months:
                break
            for cells in pools:
                outcomes = {k: settled(months, cal, k) for k in cells}
                learn(memory, stamp, cells, outcomes)
            pending.popleft()
        cohorts = []
        events = {}
        for name in ("joint", "market16"):
            now = {}
            for k in g["groups"][name]:
                if k not in r["rows"]:
                    continue
                c = w["cities"][k]
                h = c["forecast_sign"]["A"]
                if not h:
                    raise ValueError("missing direction")
                now[k] = h, abs(c["forecast_pct"]["A"])
            cohorts.append(now)
            for k in now:
                if info := choose(now, memory, k):
                    events[k] = info
        pending.append((t, cohorts))
        if events:
            ballots[t] = events
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": {
                    k: apply(
                        c, events[k] if k in events and events[k]["actions"] else None
                    )
                    for k, c in w["cities"].items()
                },
            }
        )
    return tape, ballots


def control(tape, keys, ballots):
    rows = defaultdict(list)
    for w in tape:
        t = w["origin"]
        for k, r in ballots.get(t, {}).items():
            if k not in keys:
                continue
            c = w["cities"][k]
            h = c["forecast_sign"]["A"]
            net = -h * c["observed_sign"]
            swapped = sum(
                net == 1 and w["cities"][j]["observed_sign"] == h
                for j, _ in r["support"]
            )
            rows[h, t].append((net, r, swapped))
    out = {}
    for side, h in (("up", 1), ("down", -1)):
        batches = [v for (d, _), v in rows.items() if h == d]
        all_rows = [r for b in batches for r in b]
        picked = [(y, r, x) for y, r, x in all_rows if "P" in r["actions"]]
        expected = sum(
            sum("P" in r["actions"] for _, r, _ in b) * sum(y for y, _, _ in b) / len(b)
            for b in batches
        )
        out[side] = {
            "comparable": len(all_rows),
            "errors": sum(y == 1 for y, _, _ in all_rows),
            "n": len(picked),
            "net": sum(y for y, _, _ in picked),
            "expected": expected,
            "saved": sum(y == 1 for y, _, _ in picked),
            "swaps": sum(x for _, _, x in picked),
            "votes": sum(len(r["support"]) for _, r, _ in picked),
            "months": sorted({t for _, r, _ in picked for _, t in r["support"]}),
        }
    return out
