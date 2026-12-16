"""Time a fixed three-city watchlist. Keep hindsight bounds separate from actual gates."""

from collections import Counter
from datetime import date
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_paired_study import month_counts
from .city_resale_lowpivot import weights


def signal(series, day, clock):
    cutoff = str(day)

    def available(r):
        if clock == "retrieval":
            return r["retrieved_at"][:10]
        if clock == "published":
            return r["released"]
        if clock == "archive":
            return max(r["released"], r["url_day"])
        raise ValueError("unknown retail clock")

    visible = [i for i, r in enumerate(series) if available(r) < cutoff]
    recent = visible[-6:]
    if len(recent) != 6 or recent[-1] - recent[0] != 5:
        return None
    rows = [series[i] for i in recent]
    changes = {}
    for a in "FDAT":
        v = [int(r[a]) - (0 if a == "T" else int(r["G"])) for r in rows]
        changes[a] = sum(v[3:]) - sum(v[:3])
    flags = "".join(a for a, x in changes.items() if x > 0)
    return {
        "last": rows[-1]["period"],
        "changes": changes,
        "flags": flags + ("H" if "FD" in flags else ""),
    }


def timeline(series, days, clock):
    result = {}
    for t in days:
        day = date.fromisoformat(t)
        current = signal(series, day, clock)
        if current is None:
            continue
        older = signal(series, add_months(day, -3), clock)
        if older and "H" in older["flags"]:
            current["flags"] += "Q"
        result[t] = current
    return result


def metrics(group, cities, book, stage, t):
    pool, w, _ = group
    last = add_months(
        date.fromisoformat(t).replace(day=1), -2 if stage == "initial" else -1
    )
    months = [book[add_months(last, -i)]["ticks"] for i in range(3)] if pool else []
    policies = {"P": w["P"], "U": w["U"], **{a: weights(pool, a, 1) for a in "SW"}}
    rows = np.zeros((4, 5))
    for k, r in pool.items():
        if k not in cities:
            continue
        y, f = r["pct"], r["baseline"]
        if (
            direction(f) != -1
            or direction(-f / 2) != 1
            or direction(y) != r["truth"]
            or months[0][k][0] != r["scores"]["W"]
        ):
            raise ValueError("direction or as-of mismatch")
        past = prod(b[k][0] for b in months) > 1000**3
        rows += np.outer(
            [float(v[k]) for v in policies.values()],
            [1, r["truth"] > 0, r["truth"] < 0, past, abs(y + f / 2) - abs(y - f)],
        )
    return rows


def aggregate(values, mask, n):
    slots, up, down, past, err = mask @ values
    return {
        "slots": slots,
        "captured": up,
        "lost": down,
        "net": up - down,
        "prior_up": past,
        "mae_delta_pp": err / n,
    }


def study(days, rows, size, events):
    n = len(days) * size
    live = [t for t in days if t in events]
    masks = {
        a: np.array([float(t in events and a in events[t]["flags"]) for t in days])
        for a in "HFDATQ"
    }
    hits = Counter(t[:4] for t in live if "H" in events[t]["flags"])
    total = Counter(t[:4] for t in live)
    blind = np.array([hits[t[:4]] / total[t[:4]] if t in events else 0.0 for t in days])
    p = rows[:, 0]
    z = {a: aggregate(p, mask, n) for a, mask in masks.items()}
    z["same_month"] = aggregate(rows[:, 1], masks["H"], n)
    z["same_year"] = aggregate(p, blind, n)
    delta = rows[:, :, 1] - rows[:, :, 2]
    ceiling = {}
    for j, a in enumerate("PUSW"):
        if a == "U":
            continue
        good = {
            t: float(x) for t, x in zip(days, delta[:, j], strict=True) if x > 1e-12
        }
        ceiling[a] = {
            "all": sum(good.values()),
            "available": sum(x for t, x in good.items() if t in events),
            "months": good,
        }
    draws = {}
    for length in (12, 24):
        totals = month_counts(tuple(days), length) @ (masks["H"] * delta[:, 0])
        draws[length] = np.quantile(totals, [0.025, 0.975]).tolist()
    return {
        "n": n,
        "available": len(live),
        "triggered": int(masks["H"].sum()),
        "arms": z,
        "ceiling": ceiling,
        "intervals": draws,
    }


def passes(result, primary=False):
    for tag in ("all", "last32"):
        z = result[tag]
        arms = z["arms"]
        h = arms["H"]
        if h["mae_delta_pp"] > 0 or h["net"] < 0:
            return False
        if primary:
            continue
        if h["net"] <= max(0, arms["same_year"]["net"], arms["same_month"]["net"]):
            return False
        if tag == "all" and any(v[0] <= 0 for v in z["intervals"].values()):
            return False
    return True
