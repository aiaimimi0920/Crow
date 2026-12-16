"""Cross-pool updates constrained by worst non-overlapping origin phase."""

from collections import Counter
from datetime import date
from math import expm1

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_zoneresidual import mature
from .city_resale_zoneslope import PATHS

GRID = tuple(i / 4 for i in range(-4, 5))


def paths(g):
    seq = []
    for w in g["windows"]:
        cells = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NLJ"}
            j = f["J"]
            item = w["exposures"].get(k)
            if item:
                market, region = (100 * expm1(item[a]) for a in "MR")
                f.update(P=j + (region - market), C=market, A=region)
            else:
                f.update(dict.fromkeys(PATHS, j))
            cells[k] = {**c, "forecast_pct": f, "scored": bool(item)}
        seq.append({**w, "cities": cells})
    return {**g, "windows": seq}


def adjust(f, path, scale):
    j = f["J"]
    y = j + scale * (f[path] - j)
    return y if bool(direction(y)) == bool(direction(j)) else j


def choose(table, mae_only=False):
    best = ()
    selected = 0.0
    for scale, (phases, saved) in table.items():
        if not mae_only and (saved < 0 or min(phases) < 0 or sum(phases) <= 0):
            continue
        priority = () if mae_only else (min(phases), sum(phases))
        score = (*priority, saved, -abs(scale), scale)
        if score > best:
            best = score
            selected = scale
    return selected


class Learner:
    def __init__(self, donors, recipients):
        if not donors or set(donors) & set(recipients):
            raise ValueError("invalid donor pool")
        self.keys = sorted(donors)
        self.months: list[str] = []
        self.tables = {p: {scale: ([0] * 6, 0.0) for scale in GRID} for p in PATHS}

    def learn(self, w, index):
        cells = [w["cities"][k] for k in self.keys if w["cities"][k]["scored"]]
        if not cells:
            return
        self.months.append(w["origin"])
        for c in cells:
            f = c["forecast_pct"]
            y, h = c["observed_pct"], c["observed_sign"]
            error = abs(f["J"] - y)
            hit = int(direction(f["J"]) == h)
            for p, table in self.tables.items():
                for scale, (phases, saved) in table.items():
                    v = adjust(f, p, scale)
                    phases[index % 6] += int(direction(v) == h) - hit
                    table[scale] = phases, saved + (error - abs(v - y))

    def model(self):
        scales = dict.fromkeys("PABC", 0.0)
        if len(self.months) >= 12:
            for arm, path in zip("PAB", PATHS, strict=True):
                scales[arm] = choose(self.tables[path])
            scales["C"] = choose(self.tables["P"], True)
        scales["D"] = 0.5
        return {
            "months": len(self.months),
            "last": self.months[-1] if self.months else None,
            "scales": scales,
        }


def decide(c, model):
    src = c["forecast_pct"]
    f = {a: src[a] for a in "NLJ"}
    for arm, path in zip("PABCD", "PCAPP", strict=True):
        f[arm] = adjust(src, path, model["scales"][arm])
    signs = {a: direction(v) for a, v in f.items()}
    flags = "".join(a for a in "PABCD" if signs[a] != signs["J"])
    return {**c, "forecast_pct": f, "forecast_sign": signs, "flags": flags}


def replay(g, cal, lag):
    groups = g["groups"]
    learners = {
        k: Learner(groups[donors], groups[k])
        for k, donors in (("joint", "market16"), ("market16", "donors"))
    }
    tape = []
    start = 19
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        while start < i and mature(
            g["windows"][start], cal, m, date.fromisoformat(w["issued_on"])
        ):
            for fit in learners.values():
                fit.learn(g["windows"][start], start)
            start += 1
        models = {k: fit.model() for k, fit in learners.items()}
        cells = {
            k: decide(c, models["joint" if k in groups["joint"] else "market16"])
            for k, c in w["cities"].items()
        }
        tape.append({**w, "cities": cells, "regional_models": models})
    return tape


def audit(seq, members, mapping):
    by_region: Counter = Counter()
    events = []
    counts: Counter = Counter()
    for w in seq:
        for k in members:
            c = w["cities"][k]
            if "P" in c["flags"]:
                gain = -c["forecast_sign"]["J"] * c["observed_sign"]
                by_region[mapping[k]] += gain
                events.append([w["origin"], k, gain])
        for arm in "PABCD":
            counts[arm] += any(
                w["cities"][k]["forecast_pct"][arm]
                != w["cities"][k]["forecast_pct"]["J"]
                for k in members
            )
    net = by_region.total()
    return {
        "net": net,
        "drop_province": net - max([0, *by_region.values()]),
        "no_hubei": net - by_region["湖北"],
        "months_changed": dict(counts),
        "events": events,
    }
