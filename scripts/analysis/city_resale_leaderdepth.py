"""Exact coverage of nested leadership rules and random comparison pools."""

from datetime import date
from math import comb, fsum

from .city_fold_harness import project
from .city_resale_leaderdrift import comparable
from .city_resale_leaderfreeze import margin

ARMS = "LPRFS"
PAIRS = tuple(a + "-B" for a in ARMS) + tuple("P-" + a for a in "NJKLRFS")


def action(k, points, eligible):
    blockers = margin(k, points[k], points)["blocked_by"]
    count = len(blockers)
    flags = {
        "L": not count,
        "P": count <= 1,
        "R": count <= 2,
        "F": True,
        "S": eligible.isdisjoint(blockers),
    }
    return blockers, "".join(a for a, v in flags.items() if v)


def replay(rows, pair, series):
    tape, seq = [], []
    for w in rows:
        at = w["issued_on"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        cells = {}
        eligible = None
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            b = f["B"]
            p = dict.fromkeys(ARMS, b)
            if b < 0 and comparable(pair, m, k, at):
                published, points = series[m]
                if published > at:
                    raise ValueError("unpublished opponents")
                if eligible is None:
                    eligible = {
                        name for name in points if comparable(pair, m, name, at)
                    }
                blockers, flags = action(k, points, eligible)
                p.update(dict.fromkeys(flags, -b / 2))
                y = c["observed_pct"]
                tape.append(
                    {
                        "city": k,
                        "origin": w["origin"],
                        "flags": flags,
                        "blocked_by": blockers,
                        "truth": c["observed_sign"],
                        "error_delta": abs(-b / 2 - y) - abs(b - y),
                    }
                )
            if p["L"] != f["L"]:
                raise ValueError("unmatched zero-blocker rule")
            cells[k] = project(c, {**p, **{a: f[a] for a in "BNJK"}})
        seq.append({**w, "cities": cells})
    return seq, tape


def sweep(tape, n, rivals):
    exact = [[] for _ in range(rivals + 1)]
    for e in tape:
        exact[len(e["blocked_by"])].append(e)
    gains = [sum(e["truth"] > 0 for e in bucket) for bucket in exact]
    losses = [sum(e["truth"] < 0 for e in bucket) for bucket in exact]
    errors = [fsum(e["error_delta"] for e in bucket) for bucket in exact]
    cuts = []
    for i in range(rivals + 2):
        g, l = sum(gains[:i]), sum(losses[:i])
        cuts.append(
            {
                "limit": i - 1,
                "gained": g,
                "lost": l,
                "net": g - l,
                "mae_delta_pp": fsum(errors[:i]) / n,
            }
        )
    random = []
    for size in range(rivals + 1):
        weights = [
            comb(rivals - i, size) / comb(rivals, size) for i in range(rivals + 1)
        ]
        random.append(
            {
                "size": size,
                "net": fsum(
                    w * (g - l) for w, g, l in zip(weights, gains, losses, strict=True)
                ),
                "mae_delta_pp": fsum(
                    w * e for w, e in zip(weights, errors, strict=True)
                )
                / n,
            }
        )
    return {"limits": cuts, "random": random}


def admissible(stages):
    valid = []
    for limit in range(-1, 52):
        if all(
            acceptable(g["results"][key][tag]["sweep"]["limits"], limit, key)
            for g in stages.values()
            for key in ("primary", "joint", "external", "market16")
            for tag in ("all", "recent")
        ):
            valid.append(limit)
    return valid


def acceptable(cuts, limit, key):
    row = cuts[min(limit + 1, len(cuts) - 1)]
    base = cuts[1 if key in ("primary", "joint") else 0]
    return (
        row["net"] >= base["net"] + int(key != "primary")
        and row["mae_delta_pp"] <= base["mae_delta_pp"]
    )
