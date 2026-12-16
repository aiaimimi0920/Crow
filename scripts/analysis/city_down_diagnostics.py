"""Within-month ranking of missed rebounds, conditional on four negative calls."""

from __future__ import annotations

from collections import Counter
from statistics import mean

import numpy as np

from .city_decay_stability import DRAWS
from .city_size_stability import sample


def counts(cs: list[dict]) -> dict:
    sides = Counter(c["observed_sign"] for c in cs)
    return {
        "n": len(cs),
        "up": sides[1],
        "down": sides[-1],
        "flat": sides[0],
        "above_one": sum(c["observed_pct"] > 1 for c in cs),
        "oracle_net": max(0, sides[1] - sides[-1]),
    }


def month(cs: list[dict]) -> dict:
    tabs = {i: counts([c for c in cs if c["tier"] == i]) for i in (-1, 0, 1, 2)}
    pairs: Counter[int] = Counter()
    for a, x in tabs.items():
        for b, y in tabs.items():
            pairs[(a > b) - (a < b)] += x["up"] * (y["n"] - y["up"])
    n = sum(pairs.values())
    return {
        **counts(cs),
        "tier_oracle": sum(x["oracle_net"] for x in tabs.values()),
        "win": pairs[1],
        "loss": pairs[-1],
        "tie": pairs[0],
        "auc": (pairs[1] + pairs[0] / 2) / n if n and not tabs[-1]["n"] else None,
    }


def rank(ms: list[dict]) -> dict:
    good = [m["auc"] for m in ms if m["auc"] is not None]
    w, l, t = [sum(m[k] for m in ms) for k in ("win", "loss", "tie")]
    return {
        "valid_months": len(good),
        "mean": mean(good) if good else None,
        "win": w,
        "loss": l,
        "tie": t,
        "pooled": (w + t / 2) / (w + l + t) if w + l + t else None,
    }


def intervals(days: list[str], ms: list[dict]) -> dict:
    result = {}
    for length in (12, 24):
        ix = sample(days, length)
        valid = np.array([v["auc"] is not None for v in ms])[ix].sum(1)
        totals = np.array([v["auc"] or 0.0 for v in ms])[ix].sum(1)
        vals = totals[valid > 0] / valid[valid > 0]
        result[length] = {
            "valid_draws": len(vals),
            "bounds": np.quantile(vals, [0.025, 0.975]).tolist() if len(vals) else None,
        }
    return result


def describe(ws: list[dict], detailed: bool = False) -> dict:
    data = {
        w["origin"]: {k: c for k, c in w["cities"].items() if c["unanimous"]}
        for w in ws
    }
    cells = [c for row in data.values() for c in row.values()]
    months = {d: month(list(row.values())) for d, row in data.items()}
    ms = list(months.values())
    out = {
        **{k: v for k, v in counts(cells).items() if k != "oracle_net"},
        "monthly_oracle": sum(m["oracle_net"] for m in ms),
        "monthly_tier_oracle": sum(m["tier_oracle"] for m in ms),
        "months": months,
        "tiers": {
            i: counts([c for c in cells if c["tier"] == i]) for i in (-1, 0, 1, 2)
        },
        "by_city": {
            k: counts([row[k] for row in data.values() if k in row])
            for k in ws[0]["cities"]
        },
        "annual": {
            y: counts(
                [c for d, row in data.items() if d.startswith(y) for c in row.values()]
            )
            for y in sorted({d[:4] for d in data})
        },
    }
    # The unknown era has no ranks, even if a constant score would tie every pair.
    if not detailed:
        return out
    if any(c["tier"] < 0 for c in cells):
        raise ValueError("unpublished tier")
    out.update(
        rank=rank(ms),
        intervals=intervals(list(data), ms),
        omit_city={
            k: rank(
                [month([c for j, c in row.items() if j != k]) for row in data.values()]
            )
            for k in ws[0]["cities"]
        },
        omit_year={
            y: rank([m for d, m in months.items() if not d.startswith(y)])
            for y in out["annual"]
        },
    )
    return out


def credible(press: dict, census: dict) -> bool:
    return all(
        (v["mean"] or 0) > 0.5
        for v in (
            press["rank"],
            census["rank"],
            *census["omit_city"].values(),
            *census["omit_year"].values(),
        )
    ) and all(
        v["valid_draws"] == DRAWS and v["bounds"][0] > 0.5
        for v in census["intervals"].values()
    )
