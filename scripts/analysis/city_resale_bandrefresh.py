"""Audit how often the same training snapshot drives another reversal."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_bandchoice import spaced
from .city_resale_bandduel import design
from .city_resale_identity import histories
from .city_reversal_metrics import paired

CONTROLS = "DPHJWLR"
PAIRS = tuple("F-" + k for k in "AN" + CONTROLS) + tuple(k + "-A" for k in CONTROLS)


def choose(actions, n, age, elapsed):
    if n < 36 or min(age, elapsed) < 0:
        raise ValueError("invalid active history")
    d, p = "D" in actions, "P" in actions
    return {
        "D": d,
        "P": p,
        "F": d and age < 6,
        "H": p and age < 6,
        "J": d and age == 0,
        "W": d and elapsed >= 12,
        "L": d and n >= 48,
        "R": d and age < 6 and n > 36,
    }


def clocks(rows, ids, train):
    pools = {g: tuple(sorted(train - {g})) for g in set(ids.values())}
    active = {pool: [] for pool in set(pools.values())}
    started = {}
    groups = []
    cursor = 0
    start = date.fromisoformat(rows[0]["origin"])
    for i, (w, limit) in enumerate(zip(rows, histories(rows), strict=True)):
        if str(add_months(start, i)) != w["origin"]:
            raise ValueError("nonmonthly clock")
        while cursor < limit:
            for pool, dates in active.items():
                if groups[cursor].intersection(pool):
                    dates.append(cursor)
                    if len(dates) == 36:
                        started[pool] = i
            cursor += 1
        calls = {k: (c["early"], c["call"]) for k, c in w["cities"].items()}
        x = design(calls)
        groups.append({ids[k] for k in x})
        ready = {}
        for k in x:
            pool = pools[ids[k]]
            if pool in started:
                dates = active[pool]
                ready[k] = (pool, len(dates), limit - 1 - dates[-1], i - started[pool])
        yield ready


def replay(rows, ledger, ids, train):
    index = {(t, k): (n, actions) for t, k, n, actions, _ in ledger}
    if len(index) != len(ledger):
        raise ValueError("duplicate training entry")
    out = []
    for w, ready in zip(rows, clocks(rows, ids, train), strict=True):
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            f = dict.fromkeys("F" + CONTROLS, c["call"].value)
            if k in ready:
                _, n, age, elapsed = ready[k]
                n0, actions = index.pop((t, k))
                if n0 != n:
                    raise ValueError("changed mature history")
                for arm, yes in choose(actions, n, age, elapsed).items():
                    if yes:
                        f[arm] = c["early"].value
            cs[k] = {**project(c, {**c["forecast_pct"], **f}), "clock": ready.get(k)}
        out.append({"origin": t, "cities": cs})
    if index:
        raise ValueError("missing history")
    return out


def subset(rows, index):
    out = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            if t in index:
                cs[k] = index[t][k]
            else:
                if t >= min(index):
                    raise ValueError("missing shared period")
                f = dict.fromkeys("F" + CONTROLS, c["call"].value)
                cs[k] = {**project(c, {**c["forecast_pct"], **f}), "clock": None}
        out.append({"origin": t, "cities": cs})
    return out


def audit(rows):
    tape = []
    monthly = Counter()
    counts = Counter()
    first = {}
    blocked = []
    for w in rows:
        t = w["origin"]
        batches = defaultdict(list)
        for k, c in w["cities"].items():
            if not c["clock"]:
                continue
            pool, n, age, elapsed = c["clock"]
            f = c["forecast_sign"]
            actions = "".join(a for a in "F" + CONTROLS if f[a] != f["A"])
            tape.append([t, k, pool, n, age, elapsed, actions])
            if "F" in actions:
                gain = f["F"] * c["observed_sign"]
                monthly[t] += gain
                counts[t] += 1
                batches[pool, n].append(gain)
            elif "D" in actions:
                blocked.append(c)
        for snapshot, batch in batches.items():
            first.setdefault(snapshot, mean(batch))
    values = [monthly[w["origin"]] for w in rows]
    return {
        "ledger": tape,
        "spaced": spaced(rows, "F"),
        "action_months": len(counts),
        "drop12": sum(values)
        - max([0] + [sum(values[i : i + 12]) for i in range(len(values) - 11)]),
        "outside": sum(
            v for t, v in monthly.items() if t[:7] not in ("2023-03", "2023-04")
        ),
        "snapshots": len(first),
        "snapshot_net": sum(first.values()),
        "equal_month": mean(monthly[t] / counts[t] for t in counts) if counts else None,
        "blocked": paired(blocked, "D", "A"),
    }


def evaluate(rows, prior):
    results = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][arm] != prior[tag]["scores"][arm] for arm in "ANPD"):
            raise ValueError("unmatched duel")
        results[tag] = {**z, "audit": audit(seq)}
    return results
