"""Distinguish a new majority from losing the supermajority against a switch."""

from collections import defaultdict
from datetime import date

from . import city_resale_switchpath as path
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_resale_rolloff import extra_checks, periods
from .city_reversal_metrics import paired

__all__ = ("ARMS", "PAIRS", "audit", "extra_checks", "replay")
ARMS = "NBDALCH"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def poll(other, old, now, ids):
    def signs(w):
        m = date.fromisoformat(w["reference_month"] + "-01")
        return {
            k: direction(prices(other, m, k, 1, w["issued_on"])[0] - 1000)
            for k in other[m]["ticks"]
        }

    earlier, latest = signs(old), signs(now)
    if (
        earlier.keys() != latest.keys()
        or earlier.keys() & ids.keys()
        or (len(ids), len(earlier)) not in ((52, 16), (16, 52))
    ):
        raise ValueError("unmatched reference panel")
    return [(v, latest[k]) for k, v in earlier.items()]


def support(votes, s):
    a, b = ([s * r[j] for r in votes] for j in (0, 1))
    x, y = sum(a), sum(b)
    rising = y - x > max(0, max(v - u for u, v in zip(a, b, strict=True)))
    positive = y > max(0, max(b))
    cross = x <= min(0, min(a))
    n = len(a)
    exit_line = 3 * a.count(-1) >= 2 * n > 3 * b.count(-1)
    accept = {
        "B": rising and positive,
        "D": False,
        "A": rising,
        "L": positive,
        "C": cross and positive,
        "H": 3 * b.count(1) >= 2 * n,
    }
    return accept, [x, y, a.count(-1), b.count(-1), exit_line]


def entry(old, now, layer):
    if layer == "U":
        return "base"
    order = "UQTDZXN" if "Q" in old else "UN"
    prev = order[order.index(layer) - 1]
    a, b = [direction(f[prev]) != direction(f[layer]) for f in (old, now)]
    if not (a or b):
        raise ValueError("no change at switch layer")
    return "both" if a and b else "initial" if a else "revision"


def replay(windows, clock, book, ids, train):
    data, (pair, other) = book
    old = {w["origin"]: w for w in data[1]["initial"]}
    panel = data[2]["simple" if windows is data[2]["current"] else "joint"]
    ref = {w["origin"]: w["cities"] for w in panel}
    baseline = path.replay(windows, clock, (data, pair), ids, train)
    rows = []
    for w, row in zip(windows, baseline, strict=True):
        t = w["origin"]
        votes = poll(other, old[t], clock[t], ids) if data[0] == "revision" else None
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["N"])
            z = row["cities"][k]
            record = None
            if z["path"]:
                s, _, layer, _ = z["path"]
                accept, detail = support(votes, s)
                p.update(
                    {a: z["forecast_pct"]["D"] for a, yes in accept.items() if not yes}
                )
                timing = entry(ref[t][k]["forecast_pct"], f, layer)
                record = [s, layer, timing, *detail]
            cells[k] = {**project(c, p), "basket": record}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        for label in periods(t):
            by[label].extend(w["cities"].values())
        for k, c in w["cities"].items():
            detail = c.get("basket")
            if detail:
                _, layer, timing, *_, exit_line = detail
                events.append([t, k, *detail])
                for name in (
                    "all",
                    band(c),
                    "exit" if exit_line else "other",
                    layer + "_" + timing,
                ):
                    by[name].append(c)
    return {
        "events": events,
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }
