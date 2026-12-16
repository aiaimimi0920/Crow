"""Check if prices strengthen among the same supporters at both releases."""

from collections import defaultdict
from datetime import date

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band, extra_checks, releases
from .city_reversal_metrics import paired

__all__ = ("ARMS", "PAIRS", "audit", "extra_checks", "replay")

ARMS = "NBDPACFL"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def movements(cal, clock, ids):
    m = date.fromisoformat(clock["reference_month"] + "-01")
    return {k: prices(cal, m, k, 2, clock["issued_on"]) for k in ids}


def strength(changes, key, s, votes):
    def support(pair):
        return all(s * (v - 1000) > 0 for v in pair)

    votes_all = [s * direction(y - x) for k, (x, y) in changes.items() if k != key]
    same = [
        s * direction(y - x)
        for k, (x, y) in changes.items()
        if k != key and support((x, y))
    ]
    x, y = changes[key]
    own = support((x, y)) and s * (y - x) > 0
    n, a, b, _, _ = votes
    p = 2 * min(a, b) > n
    net = sum(same)
    accept = {
        "D": False,
        "P": p,
        "B": p and net > 1,
        "A": net > 1,
        "C": p and net > 0,
        "F": p and sum(votes_all) > 1,
        "L": p and own,
    }
    return accept, [p, len(same), net, sum(votes_all), own]


def replay(windows, clock, book, ids, train):
    rows = []
    for w, info in releases(windows, clock, book, ids):
        t = w["origin"]
        changes = movements(book[1], clock[t], ids) if info else {}
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            event = None
            if k in info:
                s, prior, votes = info[k]
                accept, event = strength(changes, k, s, votes)
                p.update({a: n if yes else prior for a, yes in accept.items()})
            cells[k] = {**project(c, p), "strength": event}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        for k, c in w["cities"].items():
            detail = c.get("strength")
            if not detail:
                continue
            p, _, net, _, _ = detail
            tag = ("majority" if p else "minority") + ("_fast" if net > 1 else "_slow")
            side = c["forecast_sign"]["N"]
            group = band(c)
            for name in ("all", tag, tag + "_" + str(side), group, group + "_" + tag):
                by[name].append(c)
            events.append([w["origin"], k, side, group, *detail])
    return {
        "events": events,
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }
