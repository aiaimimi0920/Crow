"""Local, age-dependent monthly transition kernels with a publication gap."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean, median

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
START = date(2013, 1, 1)
SIDES = (-1, 0, 1)


def fit(seq):
    history = seq[:-1]
    neg = [v for v in history if v < 1000]
    pos = [v for v in history if v > 1000]
    if len(history) < 36 or not neg or not pos:
        return None
    counts = Counter()
    state = None
    for i, v in enumerate(seq):
        s = int(v > 1000) - int(v < 1000)
        if state and i < len(history):
            counts[state, s] += 1
        state = advance(state, s)
    kernels = []
    for side in SIDES:
        pool = [0.5 + sum(counts[(side, a), b] for a in (1, 2, 3)) for b in SIDES]
        prior = [x / sum(pool) for x in pool]
        for a in (1, 2, 3):
            freq = [
                counts[(side, a), b] + 6 * q for b, q in zip(SIDES, prior, strict=True)
            ]
            kernels.append(([v / sum(freq) for v in freq], prior))
    return state, kernels, int(2 * median(neg)), int(2 * median(pos))


def advance(state, s):
    return (s, min(3, state[1] + 1) if state and state[0] == s else 1)


def propagate(batch, gap, pooled=False):
    # Each vector has one coordinate per independent city-origin.
    kernels = np.array([v[1] for v in batch])[:, :, int(pooled), :]
    low = np.array([v[2] for v in batch], dtype=object)
    high = np.array([v[3] for v in batch], dtype=object)
    dist = {}
    for i, (state, *_) in enumerate(batch):
        key = (state, 0, 0)
        if key not in dist:
            dist[key] = np.zeros(len(batch))
        dist[key][i] = 1
    for step in range(gap + 6):
        future = defaultdict(lambda: np.zeros(len(batch)))
        for (state, n, p), mass in dist.items():
            idx = 3 * (state[0] + 1) + state[1] - 1
            for s in SIDES:
                target = (
                    advance(state, s),
                    n + int(step >= gap and s < 0),
                    p + int(step >= gap and s > 0),
                )
                future[target] += mass * kernels[:, idx, s + 1]
        dist = future
    totals = defaultdict(lambda: np.zeros(len(batch)))
    for (_, n, p), mass in dist.items():
        totals[n, p] += mass
    if not np.allclose(sum(totals.values()), 1, rtol=0, atol=1e-12):
        raise ValueError("lost probability mass")
    down = np.zeros(len(batch))
    up = np.zeros(len(batch))
    for (n, p), mass in totals.items():
        value = low**n * high**p
        base = 2000 ** (n + p)
        down += mass * (value < base)
        up += mass * (value > base)
    return list(zip(down.tolist(), up.tolist(), strict=True))


def sample(cal, info, keys):
    m = date.fromisoformat(info["reference_month"] + "-01")
    t = date.fromisoformat(info["origin"]).replace(day=1)
    gap = (t.year - m.year) * 12 + t.month - m.month
    if gap not in (1, 2):
        raise ValueError("unexpected publication gap")
    rows = []
    q = START
    while q <= m:
        r = cal[q]
        at = info["issued_on"]
        if r["public_by_day"] > at or (q < m and r["public_by_day"] == at):
            raise ValueError("premature price")
        rows.append(r["ticks"])
        q = add_months(q, 1)
    return gap, {k: v for k in keys if (v := fit([r[k][0] for r in rows]))}


def probabilities(cal, windows, clock):
    samples = {}
    gaps = set()
    for w in windows:
        t = w["origin"]
        gap, batch = sample(cal, clock[t], w["cities"])
        gaps.add(gap)
        samples.update({(t, k): v for k, v in batch.items()})
    if not samples:
        return {}
    (gap,) = gaps
    batch = list(samples.values())
    return {
        key: (v[0], b, c, y)
        for key, v, b, c, y in zip(
            samples,
            batch,
            propagate(batch, gap),
            propagate(batch, gap, True),
            propagate(batch, 0),
            strict=True,
        )
    }


def decide(f, side, record):
    a = f["B"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if not side or not record:
        return p, None
    state, *paths = record
    b, c, y = [v[int(side < 0)] for v in paths]
    yes = b > 2 / 3 + 1e-12
    controls = {
        "B": yes,
        "C": c > 2 / 3 + 1e-12,
        "Y": y > 2 / 3 + 1e-12,
        "P": b > 0.5 + 1e-12,
        "H": state[0] * side < 0,
        "R": yes and c > 2 / 3 + 1e-12,
    }
    p.update({arm: -a / 2 for arm, flip in controls.items() if flip})
    return p, {"age": state[1], "B": b, "C": c, "Y": y}


def replay(windows, clock, book, ids, train):
    probs = probabilities(book[1][0][0], windows, clock)
    out = []
    for w in union.replay(windows, clock, book, ids, train):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            p, risk = decide(
                c["forecast_pct"], c["forecast_sign"]["B"], probs.get((t, k))
            )
            cells[k] = {
                **project(c, p),
                "risk": risk,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def timing(series, arm):
    scores = {}
    count = 0
    for k, rows in series.items():
        ups = [(i, c["risk"][arm]) for i, c in rows if c["observed_sign"] > 0]
        downs = [(i, c["risk"][arm]) for i, c in rows if c["observed_sign"] < 0]
        pairs = [a - b for i, a in ups for j, b in downs if abs(i - j) >= 6]
        if pairs:
            scores[k] = mean(
                1 if d > 1e-12 else 0 if d < -1e-12 else 0.5 for d in pairs
            )
            count += len(pairs)
    return {
        "pairs": count,
        "cities": scores,
        "mean": mean(scores.values()) if scores else None,
    }


def calibration(cs):
    def miss(c):
        return int(c["observed_sign"] * c["forecast_sign"]["A"] < 0)

    return {
        "n": len(cs),
        "misses": sum(map(miss, cs)),
        "actions": paired(
            [c for c in cs if c["forecast_sign"]["B"] != c["forecast_sign"]["A"]],
            "B",
            "A",
        ),
        **{
            a: {
                "expected": sum(c["risk"][a] for c in cs),
                "brier": mean((c["risk"][a] - miss(c)) ** 2 for c in cs),
            }
            for a in "BCY"
        },
    }


def audit(rows):
    groups = defaultdict(list)
    series = defaultdict(list)
    seen = {}
    years = Counter()
    phases = [0] * 6
    events = []
    spaced = []
    for i, w in enumerate(rows):
        t = w["origin"]
        for k, c in w["cities"].items():
            if not c.get("risk"):
                continue
            f = c["forecast_sign"]
            groups["all"].append(c)
            groups[str(c["risk"]["age"])].append(c)
            if f["A"] < 0:
                series[k].append((i, c))
            if t >= "2023-09":
                groups["late"].append(c)
            years[t[:4]] += 0
            if f["B"] != f["A"]:
                net = f["B"] * c["observed_sign"]
                events.append([t, k, net])
                phases[(int(t[5:7]) - 1) % 6] += net
                years[t[:4]] += net
                if i >= seen.get(k, -6) + 6:
                    spaced.append(c)
                    seen[k] = i
    return {
        **yearly.audit(rows),
        "risk": {tag: calibration(cs) for tag, cs in groups.items()},
        "timing": {a: timing(series, a) for a in "BCY"},
        "actions": {
            "events": events,
            "spaced": paired(spaced, "B", "A"),
            "without_two": sum(sorted(years.values())[:-2]),
            "phases": phases,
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
        if name in ("joint", "market16"):
            q = g["all"]["audit"]["risk"]["all"]
            checks[name + "_duration"] = q["B"]["brier"] < q["C"]["brier"]
    z = stats["joint"]["all"]
    e = z["audit"]["actions"]
    checks["stable_increment"] = (
        min(e["without_two"], e["spaced"]["net"]) > 0 and min(e["phases"]) >= 0
    )
    checks["blocks_increment"] = all(
        z["intervals"][j]["B-A"]["hit_delta_pp"][0] > 0 for j in (12, 24)
    )
    return {}
