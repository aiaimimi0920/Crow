"""Calibrate quarterly price folds without mixing city cohorts or release schedules."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import date
from math import isclose, prod
from statistics import mean, median

from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDLCHR"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + ("B-D", "B-L", "B-C", "H-D")
MIN_MONTHS = 36


def features(ticks, n):
    raw = prod(ticks) - 10**9
    if not raw and not n:
        return None
    d = next(
        (
            i
            for i in range(4)
            if isclose(n, raw / 10**7 * (-0.5) ** i, rel_tol=0, abs_tol=1e-11)
        ),
        None,
    )
    if d is None or not direction(n):
        raise ValueError("unmatched quarterly fold")
    band = sum(abs(raw) >= limit * 10**6 * 2**d for limit in (3, 10, 30))
    s = 1 if raw > 0 else -1
    stable = s * (prod(2 * x - s for x in ticks) - 2000**3) > 0
    local = -s if s * (ticks[-1] - 1000) < 0 else s
    return {
        "layer": d,
        "band": band,
        "stable": stable,
        "opposite": local != direction(n),
    }


def keys(f):
    d, b = f["layer"], f["band"]
    return {"B": (d, b), "D": (None, b), "L": (d, None), "C": (None, None)}


def learn(history, rows, ids, allowed):
    cells = defaultdict(list)
    for k, c in rows.items():
        if ids[k] not in allowed or not c["fold"]:
            continue
        s = c["forecast_sign"]["N"]
        for key in keys(c["fold"]).values():
            cells[key].append((s == c["observed_sign"], s * c["observed_pct"]))
    for key, values in cells.items():
        p, m = zip(*values)
        history[key].append((mean(p), median(m)))


def estimate(history):
    return {
        key: (mean(p), median(m), len(a))
        for key, a in history.items()
        if len(a) >= MIN_MONTHS
        for p, m in [zip(*a)]
    }


def predict(n, f, table):
    calls = dict.fromkeys(ARMS, n)
    risk = {}
    if not f or not table:
        return calls, risk
    options = keys(f)
    for arm, path in (("B", "BDC"), ("D", "DC"), ("L", "LC"), ("C", "C")):
        source = next(a for a in path if options[a] in table)
        p, m, size = table[options[source]]
        risk[arm] = (p, m, size, source)
        if direction(m) > 0 or (direction(m) < 0 and p < 0.5):
            calls[arm] = direction(n) * m
    if direction(calls["B"]) == direction(n):
        calls["H"] = calls["B"]
    else:
        calls["R"] = -n
    return calls, risk


def replay(windows, clock, cal, ids, train):
    histories = {g: defaultdict(list) for g in set(ids.values())}
    pending = deque()
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        day = info["issued_on"]
        m = date.fromisoformat(info["reference_month"] + "-01")
        while pending and pending[0][0] < day:
            _, batch = pending.popleft()
            for group, h in histories.items():
                learn(h, batch, ids, train - {group})
        tables = {g: estimate(h) for g, h in histories.items()}
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            f = features(prices(cal, m, k, 3, day), n)
            calls, risk = predict(n, f, tables[ids[k]])
            cells[k] = {**project(c, calls), "fold": f, "confidence": risk}
        pending.append((info["label_ready"], cells))
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    rated = []
    for w in rows:
        for c in w["cities"].values():
            if "fold" not in c:
                continue
            f = c["fold"]
            if not f:
                by["zero"].append(c)
                continue
            d, b = f["layer"], f["band"]
            for key in (
                f"layer_{d}",
                f"band_{b}",
                f"{d}:{b}",
                "stable" if f["stable"] else "ambiguous",
                "opposed" if f["opposite"] else "agreed",
            ):
                by[key].append(c)
            if c["confidence"]:
                rated.append(c)
                by["source_" + c["confidence"]["B"][3]].append(c)
    return {
        "rated": len(rated),
        "brier": {
            a: mean((c["confidence"][a][0] - hit(c, "N")) ** 2 for c in rated)
            for a in "BDLC"
        }
        if rated
        else {},
        "strata": {
            k: {
                "N": scores(cs, "N"),
                "H-N": paired(cs, "H", "N"),
                "B-N": paired(cs, "B", "N"),
                "mean_abs_n": mean(abs(c["forecast_pct"]["N"]) for c in cs),
                "median_signed": median(
                    c["forecast_sign"]["N"] * c["observed_pct"] for c in cs
                ),
            }
            for k, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "LC":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    panels = [
        z[p] for z in (*stats.values(), *transfer.values()) for p in ("all", "recent")
    ]
    amplitude = all(r["pairs"]["H-N"]["mae_delta_pp"] < 0 for r in panels) and all(
        z["H-N"]["mae_delta_pp"][1] < 0 for z in g["intervals"].values()
    )
    risks = [z["audit"]["brier"] for z in panels]
    return {
        "amplitude_passed": amplitude,
        "risk_passed": all(
            bool(r) and r["B"] < min(r[a] for a in "DLC") for r in risks
        ),
    }
