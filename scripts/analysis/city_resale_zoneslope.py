"""Online absolute-error calibration of frozen out-of-sample corrections."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import groupby
from math import fsum

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_zoneresidual import mature
from .city_rolling import EPSILON_PP

PATHS = "PCA"


def median(points):
    values = sorted([*points, (0.0, 1.0)])
    half = fsum(w for _, w in values) / 2
    acc = 0.0
    for i, (v, w) in enumerate(values):
        acc += w
        if acc >= half:
            if acc == half and v < 0:
                v = min(0.0, values[i + 1][0])
            return max(-1.0, min(1.0, v))
    raise ValueError("invalid calibration weights")


def points(rows, a):
    out = []
    for c in rows:
        f = c["forecast_pct"]
        d = f[a] - f["J"]
        if d:
            out.append(((c["observed_pct"] - f["J"]) / d, abs(d) / len(rows)))
    return out


class Calibration:
    def __init__(self, donors, targets):
        if not donors or set(donors) & set(targets):
            raise ValueError("invalid calibration groups")
        self.keys = sorted(donors)
        self.samples: dict[str, list] = {a: [] for a in PATHS}
        self.months: list[str] = []

    def learn(self, w):
        cs = [w["cities"][k] for k in self.keys if w["cities"][k]["scored"]]
        if cs:
            self.months.append(w["origin"])
            for a in PATHS:
                self.samples[a].extend(points(cs, a))

    def estimate(self):
        n = len(self.months)
        return {
            "months": n,
            "last": self.months[-1] if n else None,
            "slopes": {a: median(self.samples[a]) for a in PATHS} if n >= 12 else {},
        }


def decide(c, slopes):
    src = c["forecast_pct"]
    f = {a: src[a] for a in "NLJ"}
    if c["scored"] and slopes:
        p = slopes["P"]
        scales = (p, max(0.0, p), min(0.0, p), slopes["C"], slopes["A"])
    else:
        scales = (0.0,) * 5
    for a, path, s in zip("PABCD", "PPPCA", scales, strict=True):
        y = f["J"] + s * (src[path] - f["J"])
        f[a] = y if bool(direction(y)) == bool(direction(f["J"])) else f["J"]
    return {
        **c,
        "forecast_pct": f,
        "forecast_sign": {k: direction(v) for k, v in f.items()},
        "calibrated": bool(c["scored"] and slopes),
    }


def replay(g, cal, lag):
    groups = g["groups"]
    fits = {
        k: Calibration(groups[donor], groups[k])
        for k, donor in (("joint", "market16"), ("market16", "donors"))
    }
    seq = g["windows"]
    out = []
    cursor = 19
    for i, w in enumerate(seq):
        m = history(cal, w, lag)[-1]
        while cursor < i and mature(
            seq[cursor], cal, m, date.fromisoformat(w["issued_on"])
        ):
            for fit in fits.values():
                fit.learn(seq[cursor])
            cursor += 1
        models = {k: f.estimate() for k, f in fits.items()}
        cells = {}
        for k, c in w["cities"].items():
            pool = "joint" if k in groups["joint"] else "market16"
            cells[k] = decide(c, models[pool]["slopes"])
        out.append(
            {
                **w,
                "plans": {"report": w["plans"]["report"], "calibration": models},
                "cities": cells,
            }
        )
    return out


def counts(seq, keys, pool):
    cnt: Counter[str] = Counter()
    for w in seq:
        if any(w["cities"][k]["calibrated"] for k in keys):
            p = w["plans"]["calibration"][pool]["slopes"]["P"]
            cnt["positive" if p > 0 else "negative" if p < 0 else "zero"] += 1
    return dict(cnt)


def event(c, path):
    f = c["forecast_pct"]
    j = Fraction(f["J"])
    d = Fraction(f[path]) - j
    if not d or not c["forecast_sign"]["J"]:
        return None
    cut = (abs(j) + Fraction(EPSILON_PP)) / abs(d)
    if cut >= 1:
        return None
    return (1 if j * d < 0 else -1, cut, -c["forecast_sign"]["J"] * c["observed_sign"])


def sweep(events, labels):
    now = {k: 0 for k in labels}
    tail = now.copy()
    best = now.copy()
    splits = eligible = 0
    for _, group in groupby(sorted(events), key=lambda x: x[0]):
        splits += 1
        for _, k, gain, recent in group:
            now[k] += gain
            if recent:
                tail[k] += gain
        for k in labels:
            best[k] = max(best[k], now[k])
        if min(now.values()) > 0 and min(tail.values()) >= 0:
            eligible += 1
    return {"nonzero_cuts": splits, "eligible": eligible, "best": best, "endpoint": now}


def envelope(stages, required):
    labels = [s + ":" + k for s in stages for k in sorted(required)]
    result = {}
    for path in PATHS:
        events: dict[int, list] = defaultdict(list)
        for stage, g in stages.items():
            seq = g["windows"]
            for i, w in enumerate(seq):
                for city, c in w["cities"].items():
                    flip = event(c, path)
                    if flip:
                        side, cut, gain = flip
                        for k in required:
                            if (k == "primary" or i >= 19) and city in g["groups"][k]:
                                events[side].append(
                                    (cut, stage + ":" + k, gain, i >= len(seq) - 70)
                                )
        result[path] = {
            name: sweep(events[side], labels)
            for side, name in ((1, "positive"), (-1, "negative"))
        }
    return result
