"""Distinguish the turning cohort's base rate from evidence in the matching leaves."""

from collections import defaultdict
from statistics import mean

import numpy as np

from .city_resale_bullmix import dedup
from .city_resale_fernfold import impact
from .city_resale_fernjack import mature, samples, summary
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import accept, score
from .city_resale_whmix import month


def risk(mat, prior):
    values = (mat[1:, 1:] + 2 * prior) / (mat[1:, :1] + 2)
    return [round(float(x), 12) for x in values.mean(axis=0)]


def baseline(mat):
    return mat[0, 1:] / mat[0, 0]


def divide(old, new):
    q, r = baseline(old), baseline(new)
    a, b, c, d = [
        risk(mat, p)[0] for mat, p in ((old, q), (old, r), (new, q), (new, r))
    ]
    return {
        "grid": [a, b, c, d],
        "prior": ((b - a) + (d - c)) / 2,
        "leaf": ((c - a) + (d - b)) / 2,
        "rates": [float(q[0]), float(r[0])],
    }


def estimate(cache, bits, refresh):
    if len(cache) < 12:
        return None
    matrices = [summary(batch, bits) for batch in cache.values()]
    mat = np.sum(matrices, axis=0)
    prior = baseline(mat)
    size, bad, _ = mat[1:].sum(axis=0)
    neutral = risk(mat, 0.5)
    return {
        "base": risk(mat, prior),
        "neutral": neutral,
        "floor": risk(mat, 0),
        "pooled": round(float(bad / size), 12) if size else None,
        "new": divide(mat - matrices[-1], mat) if refresh and len(cache) > 12 else None,
    }


def action(v):
    if not v:
        return ""
    keep = min(v["base"][0], v["neutral"][0]) > 0.5
    return (
        ("P" if keep else "")
        + ("B" if v["neutral"][0] > 0.5 else "")
        + ("C" if keep else "")
        + ("D" if min(v["base"][1], v["neutral"][1]) > 0.5 else "")
    )


def predict(ledger, sequence, other, source, cal, s):
    grouped = defaultdict(list)
    for r in ledger:
        grouped[r["origin"]].append(r)
    cache = {}
    rows = []
    for i, w in enumerate(sequence):
        ref = w["reference_month"]
        day = w["issued_on"]
        t = w["origin"]
        if i == 0:
            continue
        previous = other[i - 1 if s == "initial" else i]
        prior = previous["reference_month"]
        if not previous["issued_on"] < day or prior not in (
            ref,
            month(ref + "-01", -1),
        ):
            raise ValueError("nonadjacent reference clock")
        while source:
            u = next(iter(source))
            if month(u, 6) >= ref:
                break
            mature(source, u, day, ref, cal, cache)
        fresh = (
            prior != ref and bool(cache) and month(next(reversed(cache)), 6) == prior
        )
        memo = {}
        for r in grouped.pop(t, []):
            bits = tuple(r["bits"])
            if bits not in memo:
                memo[bits] = estimate(cache, bits, fresh)
            v = memo[bits]
            original = r["stress"][0]
            if bool(v) != bool(original) or (v and v["base"] != original["base"]):
                raise ValueError("different base probability")
            if v and v["new"] and v["new"]["grid"][0] != original["new"][0]:
                raise ValueError("different earlier probability")
            p = (
                None
                if not v
                else [
                    [pair[0], pair[2], v["neutral"][j]]
                    for j, pair in enumerate(r["own"]["p"])
                ]
            )
            item = {k: x for k, x in r.items() if k not in ("alt", "stress")}
            rows.append({**item, "p": p, "actions": action(v), "estimate": v})
    if grouped:
        raise ValueError("unmatched history")
    return rows


def audit(rows):
    buckets = defaultdict(list)
    for r in rows:
        v = r["estimate"]
        if not v:
            continue
        a, b = v["base"][0] > 0.5, v["neutral"][0] > 0.5
        buckets[("neither", "neutral", "old", "both")[int(a) * 2 + int(b)]].append(r)
        if v["floor"][0] > 0.5:
            buckets["floor"].append(r)
        if v["new"]:
            x, y, z, w = v["new"]["grid"]
            buckets["arrival"].append(r)
            if x <= 0.5 < w:
                buckets["enter"].append(r)
                buckets[
                    ("joint", "leaf", "prior", "either")[
                        int(y > 0.5) * 2 + int(z > 0.5)
                    ]
                ].append(r)
            if x > 0.5 >= w:
                buckets["exit"].append(r)
    return {
        k: impact(buckets[k])
        for k in (
            "old",
            "neutral",
            "both",
            "neither",
            "floor",
            "arrival",
            "enter",
            "joint",
            "leaf",
            "prior",
            "either",
            "exit",
        )
    }


def replay(panel, old, cal, parent, reference):
    out = {}
    for s, other in (("initial", "revision"), ("revision", "initial")):
        g = panel[s]
        tape = calls(g, old[s], s, cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            donors = g["groups"]["market16" if group == "other48" else "other48"]
            source = samples(tape, g, s, donors, cal)
            base = parent[s][group]
            rows = predict(
                base["ledger"], g["windows"], panel[other]["windows"], source, cal, s
            )
            seq = tape if group == "primary" else tape[19:]
            q = z[group] = score(
                seq, g["groups"][group], labels(g["windows"], cal), rows, base
            )
            for name, i in (("all", 0), ("recent", -70), ("late", -52)):
                v = q[name]
                v["previous"] = reference[s][group][name]["scores"]["P"]
                part = [r for r in rows if r["origin"] >= seq[i][0]]
                v["audit_prior"] = audit(part)
                v["ties"] = sum(
                    r["p"] is not None and r["estimate"]["pooled"] is None for r in part
                )
                v["base_error"] = mean(
                    (r["p"][0][1] - r["truth"][0]) ** 2 for r in part if r["p"]
                )
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            q["neutral"] = dedup(rows, "B")
            for a in "PCD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
