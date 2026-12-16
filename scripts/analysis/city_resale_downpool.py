"""Estimate missed-rise frequency from donor months of comparable market breadth."""

from datetime import date
from math import fsum, prod, sqrt

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_resale_flatfill import history
from .city_resale_upsplit import anchor, ranks
from .city_resale_yearmean import update
from .city_resale_zoneresidual import mature


def affinity(p, q, n):
    if p == q:
        return 1.0
    return (sqrt(p * q) + sqrt((1 - p) * (1 - q))) ** n


def state(w, cal, m, pool):
    days = [add_months(m, i) for i in range(-26, 1)]
    if any(str(cal[d][0]) > w["issued_on"] for d in days if d in cal):
        raise ValueError("future market price")
    down = sorted(k for k in pool if w["cities"][k]["forecast_sign"]["J"] < 0)

    def available(span):
        complete = all(d in cal and pool <= cal[d][1].keys() for d in span)
        if not complete and span[0] >= date(2013, 1, 1):
            raise ValueError("incomplete panel after common start")
        return complete

    if not down or not available(days[-6:]):
        return None
    rising = sum(prod(cal[d][1][k] for d in days[-6:]) > 1000**6 for k in pool)
    masses = [0] * len(down)
    if available(days):
        masses = [sum(max(cal[d][1][k] - 1000, 0) for d in days[:-3]) for k in down]
    return (len(down) / len(pool), rising / len(pool)), dict(
        zip(down, ranks(masses), strict=True)
    )


class Pool:
    def __init__(self, donors, targets):
        if not donors or not targets or donors & targets:
            raise ValueError("overlapping pools")
        self.donors = donors
        self.targets = targets
        self.log = []

    def learn(self, w, point):
        if not point:
            return
        features, down = point
        if not down.keys() <= self.donors:
            raise ValueError("unregistered donor")
        wins = sum(w["cities"][k]["observed_sign"] == 1 for k in down)
        self.log.append((w["origin"], *features, len(down), wins))

    def predict(self, point):
        trace = {"n": len(self.log), "last": self.log[-1][0] if self.log else None}
        if not point or len(self.log) < 24:
            return trace, {}
        (down, risen), order = point
        if not order.keys() <= self.targets:
            raise ValueError("unexpected targets")
        n = len(self.donors)
        weights = []
        for _, p, q, total, wins in self.log:
            a = affinity(p, down, n)
            b = affinity(q, risen, n)
            weights.append(((a * b, a, b, 1), total, wins))
        pred = {k: {} for k in order}
        trace.update(down=down, risen=risen, mass={}, rates={})
        for i, arm in enumerate("PBCD"):
            mass = fsum(ws[i] * total for ws, total, _ in weights)
            trace["mass"][arm] = mass
            if mass < n:
                continue
            rate = (0.5 + fsum(ws[i] * y for ws, _, y in weights)) / (1 + mass)
            trace["rates"][arm] = rate
            values = list(order.values())
            probs = anchor(values, rate) if any(values) else [rate] * len(values)
            for k, p in zip(order, probs, strict=True):
                pred[k][arm] = p
                if arm == "P":
                    pred[k]["A"] = rate
        return trace, pred


def replay(g, cal, lag):
    groups = {k: set(v) for k, v in g["groups"].items()}
    if (groups["joint"] | groups["market16"] | groups["donors"]) & set(HOLDOUT_CITIES):
        raise ValueError("reserved city")
    pairs = {"joint": "market16", "market16": "donors"}
    pools = {k: Pool(groups[d], groups[k]) for k, d in pairs.items()}
    seq = g["windows"]
    saved = []
    tape = []
    cursor = 19
    for i, w in enumerate(seq):
        m = history(cal, w, lag)[-1]
        snapshot = {
            k: state(w, cal, m, groups[k]) if i >= 19 else None
            for k in ("joint", "market16", "donors")
        }
        saved.append(snapshot)
        while cursor < i and mature(
            seq[cursor], cal, m, date.fromisoformat(w["issued_on"])
        ):
            for k, d in pairs.items():
                pools[k].learn(seq[cursor], saved[cursor][d])
            cursor += 1
        fits = {}
        scores = {}
        for k, model in pools.items():
            fits[k], vals = model.predict(snapshot[k])
            scores.update(vals)
        cells = {}
        for k, c in w["cities"].items():
            p = scores.get(k, {})
            flags = "".join(a for a in "PABCD" if p.get(a, 0) > 0.5)
            cells[k] = {**update(c, flags), "pool_p": p, "rebound": c["rebound"]}
        tape.append({**w, "cities": cells, "pool_fit": fits})
    return tape
