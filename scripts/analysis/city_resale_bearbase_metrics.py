"""Measure prevalence error and probability improvements at matched origins."""

from math import fsum

import numpy as np


def blocks(values):
    n = len(values)
    rng = np.random.default_rng(20261216)
    starts = rng.integers(0, n, size=(4000, (n + 11) // 12))
    indices = ((starts[:, :, None] + np.arange(12)) % n).reshape(4000, -1)[:, :n]
    totals = np.array(values)[indices].sum(axis=1)
    valid = totals[totals[:, 0] > 0]
    if not len(valid):
        return None
    interval = np.quantile(valid[:, 1] / valid[:, 0], [0.025, 0.975])
    return {"valid": len(valid), "interval": interval.tolist()}


def report(calendar):
    data = [row for month in calendar for row in month]
    result = {"n": len(data), "up": sum(y > 0 for _, y in data)}
    for arm in "PBCD":
        p = [v[arm] for v, _ in data]
        directions = [y for v, y in data if v[arm] > 0.5]
        errors = [(v[arm] - (y > 0)) ** 2 for v, y in data]
        result[arm] = {
            "expected": fsum(p),
            "brier": fsum(errors) / len(data) if data else None,
            "n": len(directions),
            "saved": directions.count(1),
            "wrong": directions.count(-1),
        }
    return result


def audit(tape, keys):
    samples = {
        name: []
        for name in ("all", "recent", "late", "outside", "majority", "minority")
    }
    gains = []
    for i, w in enumerate(tape):
        cells = [
            (k, w["rows"][k], w["cities"][k]["observed_sign"])
            for k in keys
            if k in w["rows"]
        ]
        rows = [(r["scores"], y) for _, r, y in cells]
        samples["all"].append(rows)
        if i >= len(tape) - 70:
            samples["recent"].append(rows)
        if w["origin"][:4] >= "2022":
            samples["late"].append(rows)
        samples["outside"].append(
            [(r["scores"], y) for k, r, y in cells if k != "北京"]
        )
        for name, majority in (("majority", True), ("minority", False)):
            samples[name].append(
                [(r["scores"], y) for _, r, y in cells if (r["h"] > 0.5) == majority]
            )
        gain = fsum((v["D"] - (y > 0)) ** 2 - (v["P"] - (y > 0)) ** 2 for v, y in rows)
        gains.append((len(rows), gain))
    return {
        "gain": blocks(gains),
        **{name: report(values) for name, values in samples.items()},
    }


def passes(reports):
    lift = reports["gain"]
    if not lift or lift["valid"] != 4000 or lift["interval"][0] <= 0:
        return False
    for name in ("all", "recent", "outside"):
        r = reports[name]
        if not r["n"] or r["P"]["brier"] >= r["D"]["brier"]:
            return False
    r = reports["all"]
    return all(r["P"]["brier"] < r[a]["brier"] for a in "BC")
