"""Separate learned drift, symmetric training and the original city call."""

from collections import Counter

import numpy as np

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_twinquarter import design, growth, labels

ARMS = "RISABD"
PAIRS = tuple(k + "-N" for k in ARMS) + ("B-R", "B-S", "B-A", "B-D")
COLUMNS = {"R": slice(0, 7), "S": slice(1, 7), "A": slice(0, 8), "B": slice(1, 8)}


def fit(x, y):
    """One unit of weight per date. Mirroring cancels only the intercept."""
    width = x.shape[1]
    a = x.reshape(-1, x.shape[-1])
    b = y.reshape(-1, y.shape[-1])
    gram = a.T @ a / width + np.diag([0.0] + [6.0] * 7)
    rhs = a.T @ b / width
    out = {}
    for key, sl in COLUMNS.items():
        beta = np.zeros_like(rhs)
        beta[sl] = np.linalg.solve(gram[sl, sl], rhs[sl])
        out[key] = beta
    out["I"] = out["R"].copy()
    out["I"][0] = 0
    return out


def predict(ticks, public, windows, n_signs, width, lag, previous):
    archive = {}
    x = []
    early = []
    full = []
    for i, w in enumerate(windows):
        day = w["issued_on"]
        m = i + 4 - lag
        if not public[m] <= day < public[m + 1]:
            raise ValueError("unmatched clock")
        features = np.column_stack((design(ticks[m - 2 : m + 1], width), n_signs[i]))
        for target, horizon in ((early, 3), (full, 6)):
            while (end := len(target) + 4 + horizon) < m and public[end] < day:
                y = ticks[len(target) + 5 : end + 1, :width].T
                target.append(
                    [[direction(growth(v))] for v in y]
                    if horizon == 3
                    else [labels(v)[1:] for v in y]
                )
        x.append(features[:width])
        if len(full) < 36:
            continue
        old = previous[w["origin"]]
        if (len(early), len(full)) != (old["early_n"], old["full_n"]):
            raise ValueError("maturity changed")
        a, b = [fit(np.array(x[: len(y)]), np.array(y)) for y in (early, full)]
        weights = {k: np.column_stack((a[k], b[k])) for k in a}
        pred = {k: features[width:] @ v for k, v in weights.items()}
        if not np.allclose(
            pred["R"], np.array(old["values"])[:, [0, 2, 3]], atol=1e-10, rtol=0
        ):
            raise ValueError("parent predictions changed")
        archive[w["origin"]] = {
            "early_n": len(early),
            "full_n": len(full),
            "weights": {k: v.tolist() for k, v in weights.items()},
            "values": {k: v.tolist() for k, v in pred.items()},
        }
    if archive.keys() != previous.keys():
        raise ValueError("different model dates")
    return archive


def decide(n, record, idx):
    f = dict.fromkeys("N" + ARMS, n)
    if record and direction(n):
        for k, values in record["values"].items():
            first, second, direct = values[idx]
            if direction(first) == direction(second) == -direction(n):
                f[k] = -n / 2
            if k == "B" and direction(direct) == -direction(n):
                f["D"] = -n / 2
    return f


def replay(windows, archive, cities):
    rows = []
    counts = {side: {k: Counter() for k in ARMS} for side in ("rebound", "fall")}
    spaced = Counter(n=0, net=0)
    last = {}
    index = {k: i for i, k in enumerate(cities)}
    events = []
    for i, w in enumerate(windows):
        day = w["origin"]
        record = archive.get(day)
        cells = {}
        for city, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            j = index[city]
            f = decide(n, record, j)
            cell = cells[city] = project(c, f)
            side = "rebound" if n < 0 else "fall"
            for key, count in counts[side].items():
                if f[key] != n:
                    tag = "retained" if f["R"] != n else "new"
                    count[tag] += 1
                    count[tag + "_gained"] += int(hit(cell, key))
                    count[tag + "_lost"] += int(hit(cell, "N"))
            if f["B"] != n and i - last.get(city, -6) >= 6:
                last[city] = i
                spaced.update(n=1, net=int(hit(cell, "B")) - int(hit(cell, "N")))
            if f["R"] != n or f["B"] != n:
                impact = np.array(record["weights"]["B"][-1]) * direction(n)
                events.append(
                    {
                        "origin": day,
                        "city": city,
                        "N": n,
                        "truth": c["observed_pct"],
                        "flips": [k for k in ARMS if f[k] != n],
                        "anchor": impact.tolist(),
                        "price": (np.array(record["values"]["B"][j]) - impact).tolist(),
                    }
                )
        rows.append({"origin": day, "cities": cells})
    return rows, counts, spaced, events


def evaluate(windows, archive, cities):
    rows, counts, spaced, events = replay(windows, archive, cities)
    out = {"actions": counts, "spaced": spaced, "events": events}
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
    checks["controls"] = all(g["pairs"]["B-" + k]["net"] > 0 for k in "RSAD")
    checks["intervals"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {**out, "checks": checks}
