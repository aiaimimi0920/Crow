"""Fit rank and raw features on identical out-of-group calendars."""

from collections import Counter

import numpy as np

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_twinquarter import growth, labels

ARMS = "BCLVHDRF"
PAIRS = tuple(k + "-N" for k in ARMS) + tuple("B-" + k for k in "CLVHDF")


def rank(seq):
    if len(seq) != 13 or not np.isfinite(seq).all():
        raise ValueError("need current value and one full year")
    base = np.abs(seq[:-1])
    v = np.abs(seq[-1])
    return (
        np.sign(seq[-1]) * ((base < v).sum(axis=0) + 0.5 * (base == v).sum(axis=0)) / 12
    )


def design(ticks, calls, i, m, width):
    if i < 12 or m < 14:
        raise ValueError("incomplete rank history")
    raw = (ticks[m - 2 : m + 1].T - 1000) / 10
    ranks = np.array(
        [rank(ticks[j - 12 : j + 1] - 1000) for j in range(m - 2, m + 1)]
    ).T
    signed = np.sign(calls[i])
    level = rank(calls[i - 12 : i + 1])

    def add(x, *cols):
        market = np.broadcast_to(x[:width].mean(axis=0), x.shape)
        return np.column_stack((x, market, *cols))

    return {
        "C": add(raw, signed),
        "L": add(raw, level),
        "V": add(ranks, signed),
        "B": add(ranks, level),
        "H": add(ranks, signed, level),
    }


def model(x, y):
    width = x.shape[1]
    a = x.reshape(-1, x.shape[-1])
    b = y.reshape(-1, y.shape[-1])
    reg = 6 * width * np.eye(a.shape[1])
    return np.linalg.solve(a.T @ a + reg, a.T @ b)


def forecast(ticks, public, windows, calls, width, lag, old):
    bank = []
    first, full = [], []
    out = {}
    for i in range(12, len(windows)):
        day = windows[i]["issued_on"]
        t = windows[i]["origin"]
        m = i + 4 - lag
        if not public[m] <= day < public[m + 1]:
            raise ValueError("rank forecast clock changed")
        x = design(ticks, calls, i, m, width)
        for history, h in ((first, 3), (full, 6)):
            while (end := 12 + len(history) + 4 + h) < m and public[end] < day:
                values = ticks[end + 1 - h : end + 1, :width].T
                history.append(
                    [[direction(growth(v))] for v in values]
                    if h == 3
                    else [labels(v)[1:] for v in values]
                )
        bank.append({k: v[:width] for k, v in x.items()})
        if t not in old:
            if len(full) >= 36:
                raise ValueError("missing parent")
            continue
        row = old[t]
        if (row["early_n"], row["full_n"]) != (len(first) + 12, len(full) + 12):
            raise ValueError("unmatched label horizon")
        scores = {"R": row["values"]["R"], "F": row["values"]["B"]}
        if len(full) >= 36:
            for k, features in x.items():
                history = np.array([v[k] for v in bank[: len(first)]])
                beta = np.column_stack(
                    (
                        model(history, np.array(first)),
                        model(history[: len(full)], np.array(full)),
                    )
                )
                scores[k] = (features[width:] @ beta).tolist()
        out[t] = {
            "values": scores,
            "early_n": len(first),
            "full_n": len(full),
            "ranks": x["B"][width:, -1].tolist(),
        }
    return out


def decide(n, record, j):
    f = dict.fromkeys("N" + ARMS, n)
    if record and direction(n):
        for k, vals in record["values"].items():
            a, b, d = vals[j]
            if direction(a) == direction(b) == -direction(n):
                f[k] = -n / 2
            if k == "B" and direction(d) == -direction(n):
                f["D"] = -n / 2
    return f


def evaluate(windows, archive, cities):
    rows = []
    index = {k: i for i, k in enumerate(cities)}
    actions = {side: {k: Counter() for k in ARMS} for side in ("rebound", "fall")}
    spaced = Counter(n=0, net=0)
    previous = {}
    events = []
    for i, w in enumerate(windows):
        t = w["origin"]
        record = archive.get(t)
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            j = index[k]
            f = decide(n, record, j)
            cell = cells[k] = project(c, f)
            if not record or "B" not in record["values"]:
                continue
            r = record["ranks"][j]
            side = actions["rebound" if n < 0 else "fall"]
            for key, count in side.items():
                if f[key] != n:
                    tag = "retained" if f["R"] != n else "new"
                    bucket = "low" if abs(r) < 0.5 else "high"
                    for prefix in (tag, bucket):
                        count[prefix + "_gained"] += int(hit(cell, key))
                        count[prefix + "_lost"] += int(hit(cell, "N"))
            if f["B"] != n:
                gain = int(hit(cell, "B")) - int(hit(cell, "N"))
                events.append([t, k, n, r, gain])
                if i - previous.get(k, -6) >= 6:
                    previous[k] = i
                    spaced.update(n=1, net=gain)
        rows.append({"origin": t, "cities": cells})
    out = {"actions_on_common_dates": actions, "events": events, "spaced": spaced}
    checks = {"spaced": spaced["net"] > 0}
    for key, seq in (("all", rows), ("recent", rows[-70:])):
        g = out[key] = summarize(seq, PAIRS)
        diff = g["pairs"]["B-N"]
        checks[key] = (
            diff["net"] > 0
            and diff["mae_delta_pp"] <= 0
            and g["scores"]["N"]["coverage"] == g["scores"]["B"]["coverage"]
        )
    g = out["all"]
    if sum(v[-1] for v in events) != g["pairs"]["B-N"]["net"]:
        raise ValueError("unmatched rank events")
    checks["controls"] = all(g["pairs"]["B-" + k]["net"] > 0 for k in "CLVHDF")
    checks["intervals"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {**out, "checks": checks}
