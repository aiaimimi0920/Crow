"""Test whether a persistent outside-market regime explains exaggerated reversal risks."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_spellrisk as prior
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = prior.ARMS
PAIRS = prior.PAIRS


def regime(row, at, current):
    if row["public_by_day"] > at or (not current and row["public_by_day"] == at):
        raise ValueError("premature peer signal")
    ticks = list(row["ticks"].values())
    for s in (-1, 1):
        if sum((q[0] - 1000) * s > 0 for q in ticks) * 2 > len(ticks):
            return s
    return 0


def condition(ticks, markets, base):
    state = None
    counts = defaultdict(Counter)
    for i, (tick, m) in enumerate(zip(ticks, markets, strict=True)):
        side = int(tick > 1000) - int(tick < 1000)
        if i and i < len(ticks) - 1 and markets[i - 1] == markets[-1]:
            counts[state][side] += 1
        state = prior.advance(state, side)
    if state != base[0]:
        raise ValueError("broken local spell")
    kernels = []
    for side in prior.SIDES:
        rows = [counts[side, a] for a in (1, 2, 3)]
        totals = sum(rows, Counter())
        prob = [(totals[v] + 0.5) / (totals.total() + 1.5) for v in prior.SIDES]
        for row in rows:
            smooth = [
                (row[v] + 6 * p) / (row.total() + 6)
                for v, p in zip(prior.SIDES, prob, strict=True)
            ]
            kernels.append((smooth, prob))
    return state, kernels, *base[2:]


def first_step(old, new, gap):
    if gap < 1:
        raise ValueError("missing publication gap")
    sums = [[0.0, 0.0] for _ in old]
    for s in prior.SIDES:
        updated = [(prior.advance(state, s), *rest) for state, *rest in old]
        paths = prior.propagate(updated, gap - 1)
        for total, path, (state, kernels, *_) in zip(sums, paths, new, strict=True):
            weight = kernels[(state[0] + 1) * 3 + state[1] - 1][0][s + 1]
            for i in range(2):
                total[i] += path[i] * weight
    return sums


def probabilities(cal, peers, windows, clock):
    if cal.keys() != peers.keys() or any(
        cal[q]["ticks"].keys() & peers[q]["ticks"].keys() for q in cal
    ):
        raise ValueError("overlapping or unmatched market")
    keys = []
    new = []
    old = []
    gaps = set()
    for w in windows:
        t = w["origin"]
        info = clock[t]
        gap, batch = prior.sample(cal, info, w["cities"])
        gaps.add(gap)
        if not batch:
            continue
        m = date.fromisoformat(info["reference_month"] + "-01")
        history = []
        q = prior.START
        while q <= m:
            history.append(q)
            q = add_months(q, 1)
        markets = [regime(peers[q], info["issued_on"], q == m) for q in history]
        for k, base in batch.items():
            ticks = [cal[q]["ticks"][k][0] for q in history]
            keys.append((t, k, markets[-1]))
            old.append(base)
            new.append(condition(ticks, markets, base))
    if not keys:
        return {}
    (gap,) = gaps
    return {
        (t, k): (s, v[0][1], b, c, y, p)
        for (t, k, s), v, b, c, y, p in zip(
            keys,
            new,
            prior.propagate(new, gap),
            prior.propagate(old, gap),
            first_step(old, new, gap),
            prior.propagate(new, gap, True),
            strict=True,
        )
    }


def decide(f, side, record):
    a = f["B"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if not side or not record:
        return p, None
    market, age, *paths = record
    risk = {arm: q[int(side < 0)] for arm, q in zip("BCYP", paths, strict=True)}
    for arm, v in risk.items():
        if v > 2 / 3 + 1e-12:
            p[arm] = -a / 2
    if p["B"] != a:
        if p["C"] != a:
            p["H"] = p["B"]
        if market * side < 0:
            p["R"] = p["B"]
    return p, {**risk, "age": age, "market": market}


def replay(windows, clock, book, ids, train):
    data, (base, peers) = book
    probs = probabilities(base[0][0], peers, windows, clock)
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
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


def audit(rows):
    out = prior.audit(rows)
    groups = defaultdict(list)
    overlap = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            if not c.get("risk"):
                continue
            r = c["risk"]
            f = c["forecast_sign"]
            groups["all"].append(c)
            groups["market_" + str(r["market"])].append(c)
            groups["aligned_" + str(f["A"] * r["market"])].append(c)
            if w["origin"] >= "2023-09":
                groups["late"].append(c)
            tag = "".join(a for a in "BC" if f[a] != f["A"])
            if tag:
                overlap[tag].append(c)
    out["selection"] = {tag: paired(cs, tag[0], "A") for tag, cs in overlap.items()}
    for tag, cs in groups.items():
        if tag not in out["risk"]:
            out["risk"][tag] = prior.calibration(cs)
        out["risk"][tag]["P"] = {
            "expected": sum(c["risk"]["P"] for c in cs),
            "brier": mean(
                (c["risk"]["P"] - int(c["forecast_sign"]["A"] * c["observed_sign"] < 0))
                ** 2
                for c in cs
            ),
        }
    return out


def extra_checks(stats, transfer, checks):
    prior.extra_checks(stats, transfer, checks)
    for name, g in (stats | transfer).items():
        if name in ("joint", "market16"):
            r = g["all"]["audit"]["risk"]
            checks[name + "_regime"] = (
                r["all"]["B"]["brier"] < r["all"]["C"]["brier"]
                and r["late"]["B"]["brier"] <= r["late"]["C"]["brier"]
            )
            checks[name + "_duration"] = r["all"]["B"]["brier"] < r["all"]["P"]["brier"]
    return {}
