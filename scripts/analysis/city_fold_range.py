"""Disentangle a cross-sectional magnitude limit from a learned reversal signal."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import date
from math import prod
from statistics import mean, median

from . import city_fold_calibration as fold
from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDLTAHFV"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + ("B-D", "B-L", "B-T", "A-H", "A-F", "A-V")


def limits(raw, ids, excluded):
    values = [v for k, v in raw.items() if ids[k] != excluded]
    if not values:
        raise ValueError("no other cohort")
    return int(2 * median(values)), int(2 * median(map(abs, values)))


def tags(n, f, raw, q):
    if not f or q * n >= 0:
        return {}
    band = f["band"]
    out = {"T": ("T", band)}
    if abs(q) * 2 ** f["layer"] >= abs(raw):
        out.update(B=("B", band), L=("L", None))
    return out


def calls(n, h, bounds, keys, history):
    q, v = bounds
    p = dict.fromkeys(ARMS, n)
    p.update(
        A=median((n, h, q / 10**7)),
        H=h,
        F=(n + h) / 2,
        V=median((n, h, direction(n) * v / 10**7)),
    )
    if "B" in keys:
        p["D"] = -n / 2
    for arm, key in keys.items():
        if key in history:
            prob, m, _ = history[key]
            if prob < 0.5 and direction(m) < 0:
                p[arm] = -n / 2
    return p


def learn(histories, batch, ids, train):
    for group, history in histories.items():
        buckets = defaultdict(list)
        for k, c in batch.items():
            if ids[k] == group or ids[k] not in train:
                continue
            for key in c["keys"].values():
                buckets[key].append(
                    (hit(c, "N"), c["forecast_sign"]["N"] * c["observed_pct"])
                )
        for key, data in buckets.items():
            p, m = zip(*data)
            history[key].append((mean(p), median(m)))


def replay(windows, clock, cal, ids, train):
    rows = fold.replay(windows, clock, cal, ids, train)
    histories = {g: defaultdict(list) for g in set(ids.values())}
    pending = deque()
    out = []
    for w in rows:
        t = w["origin"]
        info = clock[t]
        day = info["issued_on"]
        m = date.fromisoformat(info["reference_month"] + "-01")
        while pending and pending[0][0] < day:
            learn(histories, pending.popleft()[1], ids, train)
        raw = {k: prod(prices(cal, m, k, 3, day)) - 10**9 for k in w["cities"]}
        bounds = {g: limits(raw, ids, g) for g in histories}
        tables = {g: fold.estimate(h) for g, h in histories.items()}
        cells = {}
        for k, c in w["cities"].items():
            g = ids[k]
            n = c["forecast_pct"]["N"]
            keys = tags(n, c["fold"], raw[k], bounds[g][0])
            p = calls(n, c["forecast_pct"]["H"], bounds[g], keys, tables[g])
            cells[k] = {
                **project(c, p),
                "keys": keys,
                "rated": keys.get("B") in tables[g],
            }
        pending.append((info["label_ready"], cells))
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    years = defaultdict(list)
    conflict = []
    for w in rows:
        for c in w["cities"].values():
            years[w["origin"][:4]].append(c)
            if "B" in c.get("keys", {}):
                conflict.append(c)
            if any(c["forecast_sign"][a] != c["forecast_sign"]["N"] for a in "AHFV"):
                raise ValueError("magnitude rule changed direction")
    ranked = sorted(
        (sum(error(c, "A") - error(c, "N") for c in cs), y) for y, cs in years.items()
    )
    rest = [c for _, y in ranked[2:] for c in years[y]]
    return {
        "conflict": paired(conflict, "D", "N"),
        "rated": paired([c for c in conflict if c["rated"]], "B", "N"),
        "years": {
            y: {a: paired(cs, a, "N") for a in "AHFV"} for y, cs in years.items()
        },
        "best_two": [y for _, y in ranked[:2]],
        "without_two": paired(rest, "A", "N"),
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "LT":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    amplitude = all(
        r[p]["pairs"]["A-N"]["mae_delta_pp"] < 0
        for r in (*stats.values(), *transfer.values())
        for p in ("all", "recent")
    ) and all(z["A-N"]["mae_delta_pp"][1] < 0 for z in g["intervals"].values())
    beat = all(
        r[p]["pairs"]["A-" + a]["mae_delta_pp"] < 0
        for r in stats.values()
        for p in ("all", "recent")
        for a in "FHV"
    )
    return {"amplitude_passed": amplitude, "beat_alternatives": beat and amplitude}
