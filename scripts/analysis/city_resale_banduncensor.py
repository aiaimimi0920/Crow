"""Remove a size-history selection condition from a model with no size predictors."""

from collections import Counter, defaultdict
from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_bandbridge import choose
from .city_resale_bandchoice import conflict
from .city_resale_identity import histories
from .city_reversal_metrics import paired

CONTROLS = "VXJKTY"
PAIRS = tuple("Z-" + k for k in "ANW" + CONTROLS) + tuple(
    k + "-A" for k in "WDFEH" + CONTROLS
)


def design(calls):
    n = len(calls) - 1
    if n <= 0:
        raise ValueError("missing peers")
    a, b = [sum(direction(v[i].value) for v in calls.values()) for i in (0, 1)]
    out = {}
    for k, (x, y) in calls.items():
        if conflict(x, y):
            s = direction(x.value)
            u, v = abs(x.value), abs(y.value)
            out[k] = [1, s, (u - v) / (u + v), (s * a - 1) / n, (-s * b - 1) / n]
    return out


class Pool:
    def __init__(self):
        self.xx = np.diag([0.0] + [12.0] * 4)
        self.xy = np.zeros((5, 2))
        self.info = {"active": 0, "rows": 0, "first": None, "max_age": None}
        self.last = None
        self.fit = None

    def add(self, i, examples):
        if not examples:
            return
        x, y = map(np.asarray, zip(*examples, strict=True))
        self.xx += x.T @ x / len(x)
        self.xy += x.T @ y / len(x)
        self.info["active"] += 1
        self.info["rows"] += len(x)
        self.last = i
        self.fit = None

    def advance(self, t, end):
        if self.info["active"] < 36:
            return
        age = end - 1 - self.last
        if age < 0:
            raise ValueError("unmatured history")
        if self.info["first"] is None:
            self.info["first"] = t
        self.info["max_age"] = max(age, self.info["max_age"] or 0)
        if self.fit is None:
            self.fit = np.linalg.solve(self.xx, self.xy)
        self.age = age

    def signal(self, x):
        if self.fit is None:
            return None
        return [self.info["active"], self.age, *(x @ self.fit).tolist()]


def decisions(early, a, w, old, new, complete):
    def yes(z):
        return z is not None and min(z[2:]) > 1e-10

    d = complete and yes(old)
    e = yes(new)
    f = d and old[1] < 6
    h = e and new[1] < 6
    original = choose(early, a, w, d, f)
    full = choose(early, a, w, e, h)
    return {
        **{k: original[k] for k in "WVXF"},
        "D": early if d else a,
        "E": early if e else a,
        "H": early if h else a,
        "Y": full["X"],
        "Z": full["V"],
        "J": full["V"] if complete else original["W"],
        "K": a if yes(old) and old[1] >= 6 else original["W"],
        "T": a if new and new[1] >= 6 else original["W"],
    }


def train(w, i, inputs, pools):
    samples = defaultdict(list)
    for k, (x, complete, group) in inputs.items():
        c = w["cities"][k]
        y = c["observed_pct"]
        a, b = c["early"].value, c["call"].value
        gains = [direction(a) * direction(y), abs(b - y) - abs(a - y)]
        for pool in pools:
            if group in pool:
                samples[pool, True].append((x, gains))
                if complete:
                    samples[pool, False].append((x, gains))
    for (pool, full), batch in samples.items():
        pools[pool][full].add(i, batch)


def replay(rows, ids, train_ids, prior):
    groups = {k: tuple(sorted(train_ids - {g})) for k, g in ids.items()}
    pools = {p: [Pool(), Pool()] for p in sorted(set(groups.values()))}
    original = {
        (t, k): (tuple(pool), n, age, elapsed, flags)
        for t, k, pool, n, age, elapsed, flags in prior
    }
    cursor = 0
    inputs = []
    out = []
    start = {}
    for i, (w, end) in enumerate(zip(rows, histories(rows), strict=True)):
        t = w["origin"]
        while cursor < end:
            train(rows[cursor], cursor, inputs[cursor], pools)
            cursor += 1
        for pool, models in pools.items():
            for model in models:
                model.advance(t, end)
            if models[0].fit is not None:
                start.setdefault(pool, i)
        calls = {k: (c["early"], c["call"]) for k, c in w["cities"].items()}
        batch = {}
        cs = {}
        x = design(calls)
        for k, c in w["cities"].items():
            pair = calls[k]
            complete = all(z.flags is not None for z in pair)
            old = new = None
            p = groups[k]
            if k in x:
                batch[k] = (x[k], complete, ids[k])
                old, new = [h.signal(x[k]) for h in pools[p]]
            f = decisions(
                pair[0].value,
                pair[1].value,
                c["forecast_pct"]["W"] != pair[1].value,
                old,
                new,
                complete,
            )
            if complete and old:
                u, n, age, elapsed, flags = original.pop((t, k))
                if (u, n, age, elapsed) != (p, *old[:2], i - start[p]) or any(
                    (j in flags) != (f[j] != pair[1].value) for j in "DF"
                ):
                    raise ValueError("changed original state")
            if any(f[j] != c["forecast_pct"][j] for j in "WVXF"):
                raise ValueError("changed bridge action")
            cs[k] = {
                **project(c, {**c["forecast_pct"], **f}),
                "state": (p, old, new, complete) if k in x else None,
            }
        inputs.append(batch)
        out.append({"origin": t, "cities": cs})
    if original:
        raise ValueError("missing original state")
    return out, {"/".join(p): [h.info for h in models] for p, models in pools.items()}


def subset(rows, index):
    out = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            if t in index:
                cs[k] = index[t][k]
            else:
                if t >= min(index) or c["forecast_pct"]["W"] != c["call"].value:
                    raise ValueError("bad common calendar")
                cs[k] = {
                    **project(
                        c,
                        {
                            **c["forecast_pct"],
                            **dict.fromkeys("ZDFEHJKTY", c["call"].value),
                        },
                    ),
                    "state": None,
                }
        out.append({"origin": t, "cities": cs})
    return out


def audit(rows):
    groups = defaultdict(list)
    tape = []
    monthly = []
    cities = Counter()
    snapshots = Counter()
    due = {}
    distinct = 0
    for w in rows:
        day = date.fromisoformat(w["origin"])
        gain = 0
        for k, c in w["cities"].items():
            if not c["state"]:
                continue
            pool, old, new, complete = c["state"]
            f = c["forecast_sign"]
            fired = "".join(j for j in "WDFEHZVJKTY" if f[j] != f["A"])
            tape.append([w["origin"], k, pool, old, new, complete, fired])
            if "W" not in fired:
                for base, fresh in ("DF", "EH"):
                    if base in fired and fresh not in fired:
                        groups[base].append(c)
                continue
            for key in "VZ":
                if key not in fired:
                    groups[key].append(c)
            if "Z" not in fired:
                v = f["Z"] * c["observed_sign"]
                gain += v
                cities[k] += v
                snapshots[pool, new[0]] += v
                groups[str(-f["A"])].append(c)
                if due.get(k, day) <= day:
                    distinct += v
                    due[k] = add_months(day, 6)
        monthly.append(gain)
    total = sum(monthly)
    return {
        "ledger": tape,
        "outside": {j: paired(groups[j], j, "A") for j in "DE"},
        "veto": {j: paired(groups[j], "A", "W") for j in ("V", "Z", "1", "-1")},
        "snapshots": len(snapshots),
        "stress": {
            "spaced": distinct,
            "drop_city": total - max([0, *cities.values()]),
            "drop_snapshot": total - max([0, *snapshots.values()]),
            "drop12": total
            - max([0] + [sum(monthly[i : i + 12]) for i in range(len(monthly) - 11)]),
        },
    }


def evaluate(rows, prior, refresh):
    out = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        for ref, keys in ((prior, "NAWVX"), (refresh, "DF")):
            if any(z["scores"][j] != ref[tag]["scores"][j] for j in keys):
                raise ValueError("changed baseline")
        out[tag] = {**z, "audit": audit(seq)}
    return out


def accepted(results):
    for period in results.values():
        sc = period["scores"]
        if any(
            sc["Z"]["hits"] <= sc[k]["hits"]
            or sc["Z"]["mae_pp"] > sc[k]["mae_pp"] + 1e-10
            or sc["Z"]["directional_n"] != sc[k]["directional_n"]
            for k in "NAW"
        ):
            return False
    z = results["all"]
    return (
        min(z["pairs"]["Z-" + k]["net"] for k in CONTROLS) > 0
        and min(z["audit"]["stress"].values()) > 0
        and min(z["audit"]["veto"][s]["net"] for s in ("1", "-1")) > 0
        and min(y["Z-W"] for y in z["omit_year"].values()) > 0
        and min(y["Z-W"]["hit_delta_pp"][0] for y in z["intervals"].values()) > 0
    )
