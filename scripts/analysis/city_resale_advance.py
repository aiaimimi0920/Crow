"""Learn whether the current call is about to expire, using only released targets."""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from datetime import date
from math import prod, tanh

import numpy as np

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDLCFJ"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
TARGETS = ("one", "three", "truth")


def features(cal, info, ids, now, prior):
    m = date.fromisoformat(info["reference_month"] + "-01")
    counts = Counter(ids.values())

    def breadth(values):
        by = Counter()
        for k, n in values.items():
            by[ids[k]] += direction(n)
        total = sum(by.values())
        return {g: (total - by[g]) / (len(ids) - size) for g, size in counts.items()}

    a, b = breadth(now), breadth(prior)
    out = {}
    for k, n in now.items():
        s = direction(n)
        if not s or s != direction(prior[k]):
            continue
        ticks = prices(cal, m, k, 3, info["issued_on"])
        r = (prod(ticks) - 10**9) / 10**7
        out[k] = (
            s,
            np.array(
                [
                    1,
                    s,
                    tanh(abs(n)),
                    tanh(abs(prior[k])),
                    s * direction(ticks[-1] - 1000),
                    s * direction(r),
                    s * tanh(r),
                    s * a[ids[k]],
                    s * b[ids[k]],
                ]
            ),
        )
    return out


class History:
    def __init__(self):
        self.gram = np.zeros((10, 10))
        self.months = 0
        self.last = ""

    def update(self, x, y, ready, day, ids, allowed):
        if not self.last < ready < day:
            raise ValueError("out of order or immature target")
        self.last = ready
        batch = [np.append(v, s * y[k]) for k, (s, v) in x.items() if ids[k] in allowed]
        if batch:
            a = np.array(batch)
            self.gram += a.T @ a / len(batch)
            self.months += 1

    def fit(self):
        if self.months < 36:
            return None
        a = self.gram[:9, :9] + np.diag([0] + [1] * 8)
        b = self.gram[:9, 9]
        return np.linalg.solve(a, b), np.linalg.solve(a[:7, :7], b[:7])


def decide(n, x, models):
    p = dict.fromkeys(ARMS, n)
    scores = {}
    if x is None:
        return p, scores
    for target, model in models.items():
        if model is not None:
            full, small = model
            scores[target] = float(x @ full)
            scores[target + "_local"] = float(x[:7] @ small)
    tests = {
        "B": ("three", "truth"),
        "D": ("truth",),
        "L": ("three",),
        "C": ("one",),
        "F": ("one", "truth"),
        "J": ("three_local", "truth_local"),
    }
    for a, needs in tests.items():
        if all(t in scores and scores[t] < 0 for t in needs):
            p[a] = -n / 2
    return p, scores


def replay(windows, clock, book, ids, train):
    histories = {
        g: {target: History() for target in TARGETS} for g in set(ids.values())
    }
    pending = deque()
    rows = []
    past = []
    prior = {}
    for w in windows:
        t = w["origin"]
        info = clock[t]
        day = info["issued_on"]
        while pending and pending[0][0] < day:
            ready, target, x, y = pending.popleft()
            for g, h in histories.items():
                h[target].update(x, y, ready, day, ids, train - {g})
        models = {
            g: {z: h.fit() for z, h in group.items()} for g, group in histories.items()
        }
        now = {k: c["forecast_pct"]["N"] for k, c in w["cities"].items()}
        x = features(book, info, ids, now, prior) if prior else {}
        cells = {}
        for k, c in w["cities"].items():
            group = ids[k]
            p, scores = decide(now[k], x[k][1] if k in x else None, models[group])
            cells[k] = {
                **project(c, p),
                "stable": k in x,
                "fit": scores,
                "training": {
                    z: (h.months, h.last) for z, h in histories[group].items()
                },
            }
        rows.append({"origin": t, "cities": cells})
        signs = {k: direction(n) for k, n in now.items()}
        for lag, target in ((1, "one"), (3, "three")):
            if len(past) >= lag:
                pending.append((day, target, past[-lag], signs))
        pending.append(
            (
                info["label_ready"],
                "truth",
                x,
                {k: c["observed_sign"] for k, c in w["cities"].items()},
            )
        )
        pending = deque(sorted(pending, key=lambda r: r[0]))
        past.append(x)
        prior = now

    # Strictly after replay: forward calls for an unavailable-information diagnostic.
    for i, w in enumerate(rows):
        for k, c in w["cities"].items():
            c["later"] = [
                z["cities"][k]["forecast_sign"]["N"] for z in rows[i + 1 : i + 4]
            ]
    return rows


def audit(rows):
    shifts = defaultdict(list)
    events = {}
    seen = Counter()
    for w in rows:
        for k, c in w["cities"].items():
            if "later" not in c:
                continue
            n = c["forecast_sign"]["N"]
            if c["stable"]:
                seen["stable"] += 1
                if "truth" in c["fit"] and "three" in c["fit"]:
                    seen["ready"] += 1
            if c["forecast_sign"]["B"] != n:
                v = c["later"]
                seen["actions"] += 1
                if len(v) == 3:
                    seen["checkable"] += 1
                    seen["anticipated"] += int(v[2] == -n)
                events.setdefault(w["origin"], {})[k] = {
                    a: c[a] for a in ("fit", "later", "training", "observed_sign")
                } | {"N": n}
            for h, s in enumerate(c["later"], 1):
                q = c["forecast_pct"]["N"]
                row = project(c, {"N": q, "O": -q if n * s < 0 else q})
                shifts[str(h)].append(row)
                shifts[str(h) + ("_stable" if c["stable"] else "_other")].append(row)
    return {
        "oracle_only": {name: paired(cs, "O", "N") for name, cs in shifts.items()},
        "support": dict(seen),
        "actions": events,
    }


def extra_checks(stats, transfer, checks):
    pairs = stats["joint"]["all"]["pairs"]
    for a in "LCFJ":
        checks["beat_" + a] = pairs["B-" + a]["net"] > 0
    return {}
