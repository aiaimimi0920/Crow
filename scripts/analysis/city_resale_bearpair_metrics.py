"""Separate relative ranking, fixed-budget capture and absolute probability."""

from math import fsum

import numpy as np

ARMS = "PBCDA"


def measure(w, keys):
    rows = [(w["cities"][k], w["rows"][k]) for k in keys if k in w["rows"]]
    if not rows:
        return None
    y = np.array([c["observed_sign"] > 0 for c, _ in rows])
    out = {"n": len(rows), "up": int(sum(y)), "scores": {}}
    for arm in ARMS:
        values = np.array(
            [
                c["forecast_pct"]["A"] if arm == "A" else v["scores"][arm]
                for c, v in rows
            ]
        )
        wins = values[y, None] - values[None, ~y]
        out["scores"][arm] = {
            "brier_sum": float(np.sum((values - y) ** 2)) if arm != "A" else None,
            "first": float(y[values == values.max()].mean()),
            "pairs": float(((wins > 0) + 0.5 * (wins == 0)).mean())
            if wins.size
            else None,
        }
    return out


def bounds(values):
    # Preserve missing months. A draw with no discordant month cannot certify a gain.
    n = len(values)
    rng = np.random.default_rng(20261216)
    start = rng.integers(0, n, size=(4000, (n + 11) // 12))
    idx = ((start[:, :, None] + np.arange(12)) % n).reshape(4000, -1)[:, :n]
    draw = np.array(values, dtype=float)[idx]
    count = np.isfinite(draw).sum(axis=1)
    valid = count > 0
    if not valid.any():
        return None
    means = np.nansum(draw[valid], axis=1) / count[valid]
    return {
        "valid": int(valid.sum()),
        "interval": np.quantile(means, [0.025, 0.975]).tolist(),
    }


def report(calendar):
    months = [q for q in calendar if q]
    n = sum(q["n"] for q in months)
    pairs = [q["scores"] for q in months if q["scores"]["P"]["pairs"] is not None]
    result = {
        "n": n,
        "up": sum(q["up"] for q in months),
        "months": len(months),
        "split": len(pairs),
        "brier": {},
        "pairs": {},
        "first": {},
        "lift": {},
    }
    for a in ARMS:
        if a != "A":
            result["brier"][a] = (
                fsum(q["scores"][a]["brier_sum"] for q in months) / n if n else None
            )
        result["first"][a] = fsum(q["scores"][a]["first"] for q in months)
        result["pairs"][a] = (
            fsum(q[a]["pairs"] for q in pairs) / len(pairs) if pairs else None
        )
        if a in "ABC":
            diff = [
                q["scores"]["P"]["pairs"] - q["scores"][a]["pairs"]
                if q and q["scores"]["P"]["pairs"] is not None
                else None
                for q in calendar
            ]
            result["lift"][a] = bounds(diff)
    return result


def audit(tape, keys):
    all_months = [measure(w, keys) for w in tape]
    reduced = [measure(w, [k for k in keys if k != "北京"]) for w in tape]
    late = [
        r for r, w in zip(all_months, tape, strict=True) if w["origin"][:4] >= "2022"
    ]
    return {"all": report(all_months), "late": report(late), "outside": report(reduced)}


def passes(reports):
    base = reports["all"]
    losses = base["brier"]
    if losses["P"] is None or losses["P"] >= min(losses[a] for a in "BCD"):
        return False
    for a, v in base["lift"].items():
        if not v or v["valid"] != 4000 or v["interval"][0] <= 0:
            return False
        for name in ("late", "outside"):
            ranks = reports[name]["pairs"]
            if ranks["P"] is None or ranks["P"] <= ranks[a]:
                return False
    return True
