"""Smallest optimal monotone action set on two exact vote shares."""

from collections import Counter
from datetime import date
from fractions import Fraction
from itertools import combinations

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history


def point(c, arm):
    if not c["evidence"]:
        return None
    if arm == "D" and not c["own"]:
        return None
    if arm in "PABC" and not c["evidence"]["local"]:
        return None
    v = c["evidence"]["votes"]
    r, s = Fraction(*v["A"]), Fraction(*v["P"])
    if arm == "A":
        return s, r
    if arm == "B":
        return r, Fraction(0)
    if arm == "C":
        return r, -s
    return r, s


def fit(counts):
    """Sweep r up. At each r, choose a nondecreasing prefix length on sorted s."""
    if not counts:
        return [], 0
    xs = sorted({x for x, y in counts})
    ys = sorted({y for x, y in counts})
    layers = []
    prev = [0] * (len(ys) + 1)
    for x in xs:
        row = [0]
        best = 0
        value = 0
        for i, y in enumerate(ys, 1):
            value += counts.get((x, y), 0)
            best = max(best, prev[i])
            row.append(value + best)
        layers.append(row)
        prev = row
    front = []
    cap = len(ys)
    for x, row in zip(reversed(xs), reversed(layers), strict=True):
        cap = row.index(max(row[: cap + 1]))
        if cap:
            front.append((x, ys[cap - 1]))
    return front, max(prev)


def take(front, xy):
    return xy is not None and any(xy[0] >= a and xy[1] <= b for a, b in front)


def forecast(c, rules):
    flags = "".join(a for a, f in rules.items() if take(f, point(c, a)))
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    f.update({a: -f["J"] / 2 if a in flags else f["J"] for a in rules})
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("coverage changed")
    return {**c, "flags": flags, "forecast_pct": f, "forecast_sign": signs}


def month(w):
    return date.fromisoformat(w["origin"]).replace(day=1)


def add_example(w, keys, cal, counts):
    targets = [add_months(month(w), i) for i in range(1, 7)]
    for k in keys:
        c = w["cities"][k]
        y = 1
        for d in targets:
            y *= cal[d][1][k]
        sign = direction(y - 10**18)
        if sign != c["observed_sign"]:
            raise ValueError("inconsistent training label")
        for a, b in counts.items():
            pos = point(c, a)
            if pos is not None:
                b[pos] -= sign * c["forecast_sign"]["J"]


def replay(g, cal, lag):
    groups = g["groups"]
    pools = {"joint": "market16", "market16": "donors"}
    counts: dict[str, dict[str, Counter]] = {
        p: {a: Counter() for a in "PABCD"} for p in pools
    }
    cursor = 19
    tape: list[dict] = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        while cursor < len(tape):
            past = tape[cursor]
            e = month(past)
            if add_months(e, 6) >= m:
                break
            if max(cal[add_months(e, i)][0] for i in range(1, 7)) >= at:
                raise ValueError("not mature")
            for p, k in pools.items():
                add_example(past, groups[k], cal, counts[p])
            cursor += 1
        log: dict = {"last": tape[cursor - 1]["origin"] if cursor > 19 else None}
        cells = {}
        for p in pools:
            rules = {}
            trace = {}
            for arm, bins in counts[p].items():
                f, best = fit(bins)
                rules[arm] = f
                trace[arm] = {"net": best, "front": [[str(x), str(y)] for x, y in f]}
            log[p] = trace
            for k in groups[p]:
                if k in w["cities"]:
                    cells[k] = forecast(w["cities"][k], rules)
        if cells.keys() != w["cities"].keys():
            raise ValueError("incorrect pool")
        tape.append({**w, "plans": log, "cities": cells})
    return tape


def optima(events, keep):
    """Hindsight only: solve all deletion scenarios in a batch."""
    if not events:
        return np.zeros(len(keep), dtype=np.int32)
    xs = sorted({v[0] for v in events})
    ys = sorted({v[1] for v in events})
    bins: np.ndarray = np.zeros((len(xs), len(keep), len(ys) + 1), dtype=np.int32)
    for i, (x, y, gain) in enumerate(events):
        bins[xs.index(x), :, ys.index(y) + 1] += gain * keep[:, i]
    state = np.zeros_like(bins[0])
    for grid in bins:
        state = np.maximum.accumulate(state, axis=1) + np.cumsum(
            grid, axis=1, dtype=np.int32
        )
    return state.max(1)


def ceilings(rows, keep, split):
    ans: np.ndarray = np.zeros(len(keep), dtype=np.int32)
    actions = 0
    for side in (-1, 1) if split else (0,):
        idx = [i for i, row in enumerate(rows) if not side or row[2] == side]
        events = [rows[i][3:] for i in idx]
        cnt: Counter = Counter()
        for x, y, z in events:
            cnt[x, y] += z
        f, best = fit(cnt)
        actions += sum(take(f, (x, y)) for x, y, z in events)
        score = optima(events, keep[:, idx])
        if score[0] != best:
            raise ValueError("frontier mismatch")
        ans += score
    return ans, actions


def witness(seq, keys, rows, split):
    months = [str(add_months(month(seq[0]), i))[:7] for i in range(1, len(seq) + 6)]
    dates = np.array([v[0] for v in rows])
    pairs = np.array(list(combinations(range(1, len(months) + 1), 2)))
    for k in keys:
        other = np.array([v[1] != k for v in rows], dtype=bool)
        for start in range(0, len(pairs), 1024):
            chunk = pairs[start : start + 1024]
            mask = other & ~(
                ((chunk[:, :, None] > dates) & (chunk[:, :, None] <= dates + 6)).any(
                    axis=1
                )
            )
            keep = np.vstack([np.ones(len(rows), bool), mask])
            scores, _ = ceilings(rows, keep, split)
            bad = np.flatnonzero(scores[1:] == 0)
            if len(bad):
                return [k, *[months[i - 1] for i in chunk[bad[0]]]]
    return None


def audit(seq, keys, primary):
    years = [w["origin"][:4] for w in seq]
    pairs = list(combinations(sorted(set(years)), 2))
    out: dict[str, dict] = {}
    for arm, name in zip("PDV", "WSV", strict=True):
        rows = []
        for i, w in enumerate(seq):
            for k in keys:
                c = w["cities"][k]
                xy = point(c, arm)
                if xy is not None:
                    j = c["forecast_sign"]["J"]
                    rows.append((i, k, j, *xy, -j * c["observed_sign"]))
        keep = np.array(
            [[True] * len(rows)]
            + [[years[v[0]] not in p for v in rows] for p in pairs],
            dtype=bool,
        )
        out[name] = {}
        for mode, split in (("single", False), ("split", True)):
            score, n = ceilings(rows, keep, split)
            q = int(score[1:].argmin())
            z: dict = {
                "net": int(score[0]),
                "actions": n,
                "after_years": int(score[q + 1]),
                "years": pairs[q],
            }
            if primary:
                z["witness"] = witness(seq, keys, rows, split)
            out[name][mode] = z
    return out


def check(z):
    return all(
        z["all"]["added"]["P"]["net"] > z["all"]["added"][a]["net"] for a in "ABCD"
    )
