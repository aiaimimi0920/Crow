"""Separate amplitude-only shrinkage from enlargement without using realized direction."""

from math import fsum, isclose

from .city_direction import direction
from .city_resale_dipcap import interval
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls

ARMS = "JRBDPUHTS"


def protect(r, entry):
    tag, _, b, _, d = entry
    smaller = abs(b) < abs(r)
    if direction(b) != direction(r) or (not tag and b != r):
        raise ValueError("different call")
    p = b if smaller else r
    values = {
        "B": b,
        "D": d,
        "P": p,
        "U": r if smaller else b,
        "H": r / 2 if smaller else r,
        "T": p if tag and "_turn_" in tag else r,
        "S": p if tag and "_stay_" in tag else r,
    }
    if any(direction(v) != direction(r) for v in values.values()):
        raise ValueError("lost direction")
    return values


def report(seq, keys, targets):
    data = []
    monthly = []
    cities = {k: [] for k in keys}
    for t, row in seq:
        diffs = []
        for k in keys:
            v = row[k]
            y = targets[t, k][0]
            error = {a: abs(v[a] - y) for a in ARMS}
            wrong = direction(v["R"]) != direction(y)
            if wrong and error["P"] > error["R"]:
                raise ValueError("wrong side enlarged")
            for a, b, c in ("BPU", "PTS"):
                if not isclose(
                    error[a] + error["R"], error[b] + error[c], abs_tol=1e-12, rel_tol=0
                ):
                    raise ValueError("nonadditive split")
            data.append((v, y, error, wrong))
            diff = error["P"] - error["R"]
            diffs.append(diff)
            cities[k].append(diff)
        monthly.append(fsum(diffs) / len(keys))
    scores = {}
    for a in ARMS:
        scores[a] = {
            "hits": sum(direction(v[a]) == direction(y) for v, y, _, _ in data),
            "coverage": sum(bool(direction(v[a])) for v, _, _, _ in data),
            "mae": fsum(e[a] for _, _, e, _ in data) / len(data),
            "wrong_loss": fsum(e[a] for _, _, e, w in data if w),
            "actions": sum(v[a] != v["R"] for v, _, _, _ in data),
        }
    return {
        "n": len(data),
        "scores": scores,
        "band": interval(monthly),
        "drop_city": (fsum(monthly) * len(keys) - min(map(fsum, cities.values())))
        / (len(data) - len(seq)),
        "drop_six": (
            fsum(monthly) - min(fsum(monthly[i : i + 6]) for i in range(len(seq) - 5))
        )
        / (len(seq) - 6),
    }


def passes(v):
    s = v["scores"]
    p, r = s["P"], s["R"]
    return (
        p["mae"] < min(r["mae"], s["H"]["mae"])
        and p["wrong_loss"] <= r["wrong_loss"]
        and p["coverage"] == r["coverage"]
        and p["hits"] == r["hits"]
        and max(v["drop_city"], v["drop_six"]) < 0
    )


def replay(panel, old, cal, parent):
    out = {}
    for stage, g in panel.items():
        tape = calls(g, old[stage], stage, cal)
        targets = labels(g["windows"], cal)
        z = out[stage] = {"checks": {"independent": False}}
        for group in GROUPS:
            prior = parent[stage][group]
            keys = g["groups"][group]
            seq = []
            for t, _, cells in tape if group == "primary" else tape[19:]:
                row = {}
                for k in keys:
                    v = cells[k]
                    row[k] = {**v, **protect(v["R"], prior["book"][t]["cities"][k])}
                seq.append((t, row))
            q = z[group] = {}
            for name, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[name] = report(batch, keys, targets)
                v["previous"] = prior[name]["previous"]
                for a in "JRBD":
                    if any(
                        v["scores"][a][j] != value
                        for j, value in prior[name]["scores"][a].items()
                    ):
                        raise ValueError("different base scores")
            z["checks"][group] = passes(q["all"]) and passes(q["recent"])
    return out
