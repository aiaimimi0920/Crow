"""Separate new local-state information from a change in the outside regime."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_spellcycle as cycle
from . import city_resale_spellrisk as local
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = local.ARMS
PAIRS = local.PAIRS
EPS = 1e-12


def previous(ticks):
    state = None
    for v in ticks[:-1]:
        state = local.advance(state, int(v > 1000) - int(v < 1000))
    return state


def grid(cal, peers, rows, clock):
    if cal.keys() != peers.keys() or any(
        cal[q]["ticks"].keys() & peers[q]["ticks"].keys() for q in cal
    ):
        raise ValueError("unmatched or overlapping panel")
    samples = {}
    keys = {}
    old = {}
    gaps = set()
    for w in rows:
        t = w["origin"]
        info = clock[t]
        gap, batch = local.sample(cal, info, w["cities"])
        gaps.add(gap)
        sides = {k: c["forecast_sign"]["B"] for k, c in w["cities"].items()}
        m = date.fromisoformat(info["reference_month"] + "-01")
        history = []
        q = local.START
        while q <= m:
            history.append(q)
            q = add_months(q, 1)
        markets = [cycle.regime(peers[q], info["issued_on"], q == m) for q in history]
        for k, base in batch.items():
            if not sides[k]:
                continue
            changed = old.get(k, 0) * sides[k] < 0
            ticks = [cal[q]["ticks"][k][0] for q in history]
            now = cycle.condition(ticks, markets, base)
            samples[t, k, 3] = now
            if changed:
                past = (
                    now
                    if markets[-1] == markets[-2]
                    else cycle.condition(ticks, [*markets[:-1], markets[-2]], base)
                )
                state = previous(ticks)
                samples[t, k, 0] = (state, *past[1:])
                samples[t, k, 1] = (state, *now[1:])
                samples[t, k, 2] = past
            keys[t, k] = (markets[-1], markets[-2], changed, sides[k])
        old = sides
    if not samples:
        return {}
    (gap,) = gaps
    values = dict(
        zip(samples, local.propagate(list(samples.values()), gap), strict=True)
    )
    return {
        (t, k): (
            r,
            prev,
            values[t, k, 3][1],
            [values[t, k, j][int(s > 0)] for j in range(4)] if change else None,
        )
        for (t, k), (r, prev, change, s) in keys.items()
    }


def rules(points):
    oo, on, no, nn = points
    own = max(no - oo, nn - on)
    peers = max(on - oo, nn - no)
    return {
        "B": own < -EPS and peers <= EPS,
        "C": own < -EPS,
        "Y": peers < -EPS,
        "P": nn - oo < -EPS,
        "H": max(own, peers) < -EPS,
        "R": max(own, peers) <= EPS,
    }


def decide(f, old, record):
    a = f["B"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if record and record[-1]:
        if old * a >= 0:
            raise ValueError("not a reversal")
        value = min(abs(old), abs(a)) * (1 if old > 0 else -1)
        p.update({arm: value for arm, yes in rules(record[-1]).items() if yes})
    return p


def replay(windows, clock, book, ids, train):
    data, (base, peers) = book
    rows = union.replay(windows, clock, (data, base), ids, train)
    vals = grid(base[0][0], peers, rows, clock)
    old = {}
    out = []
    for w in rows:
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            record = vals.get((t, k))
            p = decide(f, old.get(k, 0), record)
            old[k] = f["B"]
            cells[k] = {
                **project(c, p),
                "grid": record,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def rank(series):
    parts = defaultdict(lambda: defaultdict(list))
    for k, data in series.items():
        for i, a, x, s in data:
            if s <= 0:
                continue
            for j, b, y, t in data:
                if t >= 0 or abs(i - j) < 6:
                    continue
                vote = 1 if x - y > EPS else 0 if x - y < -EPS else 0.5
                parts["all"][k].append(vote)
                parts["same" if a == b else "different"][k].append(vote)
                if a == b == -1:
                    parts["winter"][k].append(vote)
    return {
        tag: {
            "pairs": sum(map(len, by.values())),
            "cities": len(by),
            "mean": mean(mean(v) for v in by.values()),
        }
        for tag, by in parts.items()
    }


def audit(rows):
    series = defaultdict(list)
    groups = defaultdict(list)
    events = []
    phases = [0] * 6
    years = Counter()
    last = {}
    for i, w in enumerate(rows):
        t = w["origin"]
        for k, c in w["cities"].items():
            if not c.get("grid"):
                continue
            r, old, up, points = c["grid"]
            f = c["forecast_sign"]
            years[t[:4]] += 0
            if f["A"] < 0:
                series[k].append((i, r, up, c["observed_sign"]))
            if points:
                tag = "same" if r == old else "changed"
                groups[tag].append(c)
                if f["A"] != f["B"]:
                    net = f["B"] * c["observed_sign"]
                    events.append([t, k, net])
                    years[t[:4]] += net
                    phases[(int(t[5:7]) - 1) % 6] += net
                    if i >= last.get(k, -6) + 6:
                        groups["spaced"].append(c)
                        last[k] = i
    return {
        **yearly.audit(rows),
        "rank": rank(series),
        "flips": {
            tag: {
                "opportunities": len(cs),
                "would_gain": sum(
                    c["forecast_sign"]["A"] * c["observed_sign"] < 0 for c in cs
                ),
                "selected": paired(
                    [
                        c
                        for c in cs
                        if c["forecast_sign"]["A"] != c["forecast_sign"]["B"]
                    ],
                    "B",
                    "A",
                ),
            }
            for tag, cs in groups.items()
        },
        "actions": {
            "events": events,
            "phases": phases,
            "without_two": sum(sorted(years.values())[:-2]),
            "spaced": paired(groups["spaced"], "B", "A"),
        },
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in (stats | transfer).items():
        for period in ("all", "recent"):
            z = g[period]
            v = z["pairs"]["B-A"]
            checks[name + "_" + period + "_increment"] = (
                v["net"] >= int(name in stats)
                and v["mae_delta_pp"] <= 0
                and z["scores"]["A"]["directional_n"]
                == z["scores"]["B"]["directional_n"]
            )
    z = stats["joint"]["all"]
    e = z["audit"]["actions"]
    checks["stable_increment"] = (
        min(e["without_two"], e["spaced"]["net"]) > 0 and min(e["phases"]) >= 0
    )
    checks["blocks_increment"] = all(
        z["intervals"][j]["B-A"]["hit_delta_pp"][0] > 0 for j in (12, 24)
    )
    return {}
