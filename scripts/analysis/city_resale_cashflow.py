"""Cross-fitted risk of a unanimous resale forecast reversing before six months."""

from datetime import date
from math import log1p, tanh
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import month_counts
from .city_pmi_once import prices
from .city_resale_identity import histories
from .run_city_buyer_funds import latest

ARMS = "NBDLVFP"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
COLUMNS = {
    "B": range(11),
    "D": range(8),
    "L": range(5),
    "V": range(9),
    "F": (*range(8), 9, 10),
    "P": (*range(8), 11, 12, 13),
}


def measures(row):
    if not row:
        return None
    rates = [
        row[k + "_yoy_tenths"]
        for k in ("deposit", "mortgage", "residential", "home_value", "sales_value")
    ]
    if None in rates:
        return None
    d, m, a, v, t = [log1p(r / 1000) for r in rates]
    return [d, m, a, v - a, m - t, d - t]


def indicators(records, w):
    r = latest(records, w["origin"], w["issued_on"])
    raw = measures(r)
    if raw is None:
        return None
    q = str(add_months(date.fromisoformat(r["observation_month"] + "-01"), -3))[:7]
    lag = measures(
        next(
            (
                z
                for z in records
                if z["observation_month"] == q and z["public_by_day"] < w["issued_on"]
            ),
            None,
        )
    )
    return raw + (lag[3:] if lag else [0] * 3)


def features(f, tick, market, funds):
    n = f["N"]
    s = direction(n)
    if (
        funds is None
        or not s
        or s * (tick - 1000) < 0
        or any(direction(v) != s for v in f.values())
    ):
        return None
    return [1, s, tanh(abs(n)), tanh(s * (tick - 1000) / 5), s * market] + [
        tanh(10 * s * v) for v in funds
    ]


def update(stats, rows):
    if not rows:
        return
    x = np.array([v for v, y in rows])
    y = np.array([y for v, y in rows])
    gram, rhs = stats
    gram += x.T @ x / len(x)
    rhs += x.T @ y / len(x)


def predict(stats, x):
    if x is None or stats[0][0, 0] < 36:
        return {}
    out = {}
    for arm, cols in COLUMNS.items():
        ind = np.array(cols)
        b = np.linalg.solve(stats[0][np.ix_(ind, ind)], stats[1][ind])
        out[arm] = float(np.clip(np.array(x)[ind] @ b, 0, 1))
    return out


def replay(windows, clock, book, ids, train):
    own, other, records = book
    peers = sorted(other[min(other)]["ticks"])
    if set(peers) & set(ids) or (set(peers) | set(ids)) & set(HOLDOUT_CITIES):
        raise ValueError("overlapping or reserved cities")
    stats = {g: (np.diag([0.0] + [6.0] * 13), np.zeros(14)) for g in set(ids.values())}
    rows = []
    cursor = 0
    schedule = [clock[w["origin"]] for w in windows]
    for w, h in zip(windows, histories(schedule), strict=True):
        while cursor < h:
            for g, state in stats.items():
                sample = [
                    (
                        c["features"],
                        int(c["forecast_sign"]["N"] * c["observed_sign"] < 0),
                    )
                    for k, c in rows[cursor]["cities"].items()
                    if ids[k] != g and ids[k] in train and c["features"] is not None
                ]
                update(state, sample)
            cursor += 1
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        funds = indicators(records, info)
        market = mean(direction(prices(other, m, k, 1, at)[0] - 1000) for k in peers)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            n = f["N"]
            x = features(f, prices(own, m, k, 1, at)[0], market, funds)
            risk = predict(stats[ids[k]], x)
            p = {a: -n / 2 if risk.get(a, 0) > 0.5 else n for a in ARMS}
            cells[k] = {**project(c, p), "risk": risk, "features": x}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    samples = []
    delta = []
    for w in rows:
        batch = [
            (c["risk"], int(c["observed_sign"] * c["forecast_sign"]["N"] < 0))
            for c in w["cities"].values()
            if c.get("risk")
        ]
        samples.extend(batch)
        delta.append(
            [sum((p["B"] - y) ** 2 - (p["D"] - y) ** 2 for p, y in batch), len(batch)]
        )
    if not samples:
        return {"n": 0}
    out = {}
    for a in COLUMNS:
        pred = np.array([p[a] for p, y in samples])
        y = np.array([y for _, y in samples])
        bins = np.minimum(9, (pred * 10).astype(int))
        out[a] = {
            "mean": float(pred.mean()),
            "brier": float(np.mean((pred - y) ** 2)),
            "bins": {
                str(i): [
                    int(sum(bins == i)),
                    float(pred[bins == i].mean()),
                    int(y[bins == i].sum()),
                ]
                for i in np.unique(bins)
            },
        }
    bounds = {}
    for length in (12, 24):
        d, n = (
            month_counts(tuple(w["origin"] for w in rows), length) @ np.array(delta)
        ).T
        bounds[str(length)] = np.quantile(d[n > 0] / n[n > 0], [0.025, 0.975]).tolist()
    return {
        "n": len(samples),
        "reversals": sum(y for p, y in samples),
        "risk": out,
        "bounds": bounds,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["risk"] = all(g["audit"]["bounds"][key][1] < 0 for key in ("12", "24"))
    return {}
