"""Use other training groups to test timing separately from city selection."""

from collections import defaultdict
from fractions import Fraction

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_ceiling import ballot, band
from .city_resale_dualvote import snapshot
from .city_reversal_metrics import paired

ARMS = "NBDAIE"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def count(pool, side, switches, before, after, commercial):
    old = {k: before[k] for k in pool}
    now = {k: after[k] for k in pool}
    new = {k: commercial[k] for k in pool}
    eligible = [k for k in pool if switches.get(k) == side]
    n = sum(
        bool(ballot(old, now, k, side)) and trend.decide(new, k, side)[0]["B"]
        for k in eligible
    )
    return n, len(eligible)


def flags(yes, n, d):
    b = 2 * yes > n + 1
    return {"B": b, "D": d, "A": 2 * yes > n, "I": b and d, "E": b or d}


def replay(windows, clock, book, ids, train):
    data, (resale, new) = book
    old = {w["origin"]: w for w in data[1]["initial"]}
    panel = data[2]["simple" if windows is data[2]["current"] else "joint"]
    ref = {w["origin"]: w["cities"] for w in panel}
    baseline = trend.replay(windows, clock, book, ids, train)
    pools = {
        g: [k for k, v in ids.items() if v in train and v != g]
        for g in set(ids.values())
    }
    keys = set().union(*pools.values())
    rows = []
    for w, row in zip(windows, baseline, strict=True):
        t = w["origin"]
        switches = {}
        if data[0] == "revision":
            for k, c in w["cities"].items():
                s = direction(c["forecast_pct"]["N"])
                if s * direction(ref[t][k]["forecast_pct"]["N"]) == -1:
                    switches[k] = s
        votes = {}
        if switches:
            before = snapshot(resale, old[t], keys)
            after = snapshot(resale, clock[t], keys)
            commercial = trend.poll(new, old[t], clock[t], keys)
            for g, s in {(ids[k], v) for k, v in switches.items()}:
                votes[g, s] = count(pools[g], s, switches, before, after, commercial)
        cells = {}
        for k, c in w["cities"].items():
            p = dict.fromkeys(ARMS, c["forecast_pct"]["N"])
            record = None
            if k in switches:
                s = switches[k]
                yes, n = votes[ids[k], s]
                d = row["cities"][k]["forecast_sign"]["B"] != s
                prior = ref[t][k]["forecast_pct"]["N"]
                p.update({a: prior for a, hold in flags(yes, n, d).items() if hold})
                record = [s, yes, n, d]
            cells[k] = {**project(c, p), "wave": record}
        rows.append({"origin": t, "cities": cells})
    return rows


def selection(groups, arm):
    monthly = defaultdict(int)
    expected = Fraction()
    mixed = rows = 0
    for (t, s), cs in groups.items():
        chosen = [c for c in cs if c["forecast_sign"][arm] != s]
        if 0 < len(chosen) < len(cs):
            mixed += 1
            rows += len(cs)
        total = sum(-s * c["observed_sign"] for c in cs)
        expected += Fraction(total * len(chosen), len(cs))
        if chosen:
            monthly[t] += sum(-s * c["observed_sign"] for c in chosen)
    actual = sum(monthly.values())
    return {
        "expected": float(expected),
        "actual": actual,
        "excess": float(actual - expected),
        "mixed": mixed,
        "rows": rows,
        "monthly": dict(monthly),
        "drop_one": actual - max(monthly.values(), default=0),
    }


def audit(rows):
    by = defaultdict(list)
    batches = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        for label in trend.periods(t):
            by[label].extend(w["cities"].values())
        for k, c in w["cities"].items():
            detail = c.get("wave")
            if detail:
                s, _, _, d = detail
                batches[t, s].append(c)
                events.append([t, k, *detail])
                b = c["forecast_sign"]["B"] != s
                label = (
                    ("both" if d else "added") if b else ("removed" if d else "neither")
                )
                for name in ("all", band(c), label):
                    by[name].append(c)
    return {
        "events": events,
        "selection": {a: selection(batches, a) for a in ARMS[1:]},
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for g in {**stats, **transfer}.values():
        for period in ("all", "recent"):
            section = g[period]
            for a, z in section["audit"]["selection"].items():
                if z["actual"] != section["pairs"][a + "-N"]["net"]:
                    raise ValueError("unmatched month totals")
    return {}
