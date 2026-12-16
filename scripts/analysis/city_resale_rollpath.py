"""Use already observed next-call changes, not unobserved future prices."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import pairwise
from math import fsum, prod

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_fernfold import panels
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import periods, settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def state(k, f, prices, down, size):
    d = direction(f["R"])
    a, b = prices[k]
    return (
        d,
        d * direction(f["J"]) < 0,
        d * (b - 1000) < 0,
        d * (a * b - 1000000) < 0,
        2 * down[-d] > size,
    )


def shrink(cell, pool):
    n = pool.total()
    den = n * (cell.total() + 6)
    return [Fraction(cell[j] * n + 6 * pool[j], den) for j in range(4)]


def predict(x, fast, slow, months):
    d = x[0]
    if months < 12 or not all(slow[d][j] + slow[d][j + 1] for j in (0, 2)):
        return None
    _, b, c, e = shrink(slow[x], slow[d])
    p = c + e
    q = shrink(fast[x], fast[d])[2]
    direct = b + e
    mixed = q * e / p + (1 - q) * b / (1 - p)
    flags = "".join(
        j
        for j, v in zip("PBCD", (mixed, direct, q, x[2] and x[3]), strict=True)
        if v > Fraction(1, 2)
    )
    return flags, [float(v) for v in (mixed, direct, q, p)]


class Clock:
    def __init__(self):
        self.fast = defaultdict(Counter)
        self.slow = defaultdict(Counter)
        self.pending = {}
        self.recent = {}
        self.last = None
        self.months = 0

    def advance(self, t, day, m, now, cal):
        if self.recent:
            if self.u[:7] != month(t, -1) or self.day >= day:
                raise ValueError("nonadjacent calls")
            batch = {}
            for k, x in self.recent.items():
                f = int(direction(now[k]["R"]) * x[0] < 0)
                batch[k] = x, f
                for key in (x, x[0]):
                    self.fast[key][2 * f] += 1
            self.pending[self.u] = batch
        for u in list(self.pending):
            if month(u, 6) >= m:
                continue
            ms = periods(u)
            if any(str(cal[j][0]) >= day for j in ms):
                raise ValueError("unavailable settlement")
            for k, (x, f) in self.pending.pop(u).items():
                y = (prod(cal[j][1][k] for j in ms) - 10**18) / 10**16
                w = int(x[0] * direction(y) < 0)
                for key in (x, x[0]):
                    self.slow[key][2 * f + w] += 1
            self.months += 1
            self.last = u
        self.u, self.day = t, day
        self.recent = {}


def plan(tape, g, s, donors, keys, cal):
    if set(keys) & set(donors):
        raise ValueError("target in donor pool")
    clock = Clock()
    rows = []
    for i, (t, day, cells) in enumerate(tape[19:], 19):
        ms = history(cal, g["windows"][i], 2 if s == "initial" else 1)
        m = str(ms[-1])[:7]
        prices = {k: [cal[j][1][k] for j in ms[-2:]] for k in cells}
        counts = Counter(direction(prices[k][-1] - 1000) for k in donors)
        clock.advance(t, day, m, cells, cal)
        for k in donors:
            if not direction(cells[k]["R"]):
                continue
            own = Counter([direction(prices[k][-1] - 1000)])
            clock.recent[k] = state(k, cells[k], prices, counts - own, len(donors) - 1)
        for k in keys:
            f = cells[k]["R"]
            if not direction(f):
                continue
            x = state(k, cells[k], prices, counts, len(donors))
            result = predict(x, clock.fast, clock.slow, clock.months)
            if result is None:
                continue
            flags, ps = result
            if flags and not direction(-f / 2):
                raise ValueError("lost direction")
            rows.append(
                {
                    "stage": s,
                    "origin": t,
                    "issued": day,
                    "month": m,
                    "city": k,
                    "h": x[0],
                    "R": f,
                    "state": x,
                    "last": clock.last,
                    "months": clock.months,
                    "actions": flags,
                    "p": ps,
                }
            )
    return rows


def diagnostics(rows):
    known = [r for r in rows if r["next"] is not None]

    def mse(data, i, field):
        if not data:
            return None
        return fsum((r["p"][i] - int(r[field] > 0)) ** 2 for r in data) / len(data)

    def stats(data):
        return [
            len(data),
            sum(r["net"] > 0 for r in data),
            sum(r["net"] for r in data),
            fsum(r["half"] for r in data),
        ]

    out = {
        "n": len(rows),
        "known": len(known),
        "w": [mse(rows, i, "net") for i in (0, 1)],
        "f": [mse(known, i, "next") for i in (2, 3)],
        "only": {
            a: stats([r for r in rows if a in r["actions"] and b not in r["actions"]])
            for a, b in ("PB", "BP")
        },
    }
    for j, v in (("turned", 1), ("held", 0), ("unknown", None)):
        data = [r for r in rows if r["next"] == v]
        out[j] = {
            "all": stats(data),
            **{a: stats([r for r in data if a in r["actions"]]) for a in "PBCD"},
        }
    return out


def assess(seq, keys, targets, rows, prior, ref):
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = evaluate(seq[i:], keys, targets, part)
        for a in "JR":
            if any(
                x != prior[tag]["scores"][a][key] or x != ref[tag]["scores"][a][key]
                for key, x in v["scores"][a].items()
            ):
                raise ValueError("unpaired baseline")
        v["previous"] = ref[tag]["scores"]["P"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["study"] = diagnostics(part)
    return q


def qualifies(q):
    if not passes(q):
        return False
    for tag in ("all", "recent"):
        a, b = [q[tag]["scores"][j] for j in "PB"]
        if (
            a["hits"] <= b["hits"]
            or a["mae"] > b["mae"]
            or a["coverage"] < b["coverage"]
        ):
            return False
    return all(
        a is not None and a <= b for a, b in (q["all"]["study"][j] for j in ("w", "f"))
    )


def replay(panel, old, cal, previous, reference):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        z = out[s] = {"checks": {"independent": False}}
        groups = g["groups"]
        full = sorted(groups["other48"])
        planned = {
            a: plan(tape, g, s, full, groups[a], cal) for a in ("primary", "market16")
        }
        planned["other48"] = []
        for name, keys in panels(groups).items():
            if name != "simple":
                planned["other48"].extend(
                    plan(tape, g, s, sorted(set(full) - set(keys)), keys, cal)
                )
        targets = labels(g["windows"], cal)
        following = {a[0]: b[2] for a, b in pairwise(tape)}
        for group, rows in planned.items():
            rows.sort(key=lambda r: (r["origin"], r["city"]))
            settle(rows, targets, cal)
            for r in rows:
                nxt = following.get(r["origin"])
                r["next"] = (
                    None
                    if nxt is None
                    else int(direction(nxt[r["city"]]["R"]) * r["h"] < 0)
                )
            seq = tape if group == "primary" else tape[19:]
            z[group] = assess(
                seq,
                groups[group],
                targets,
                rows,
                previous[s][group],
                reference[s][group],
            )
    for group in GROUPS:
        pair = dedup([r for z in out.values() for r in z[group]["ledger"]], "P")
        for z in out.values():
            z[group]["paired"] = pair
            z["checks"][group] = qualifies(z[group])
    return out
