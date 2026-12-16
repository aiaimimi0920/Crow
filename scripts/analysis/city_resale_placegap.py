"""Symmetric paired price corrections with a fixed provincial forecast mean."""

from collections import Counter, defaultdict
from math import fsum, prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_chainbias import predict
from .city_resale_flatfill import history


def corrections(edges, calls, lagged):
    degree = Counter()
    changes = {k: defaultdict(list) for k in ("local", "overall")}
    for k, j in edges:
        degree.update((k, j))
        for mode, groups in changes.items():
            gap = lagged[k] - lagged[j] if mode == "local" else 0
            amount = (gap - (calls[k] - calls[j])) / 4
            groups[k].append(amount)
            groups[j].append(-amount)
    cap = max(degree.values())
    offsets = {k: {} for k in degree}
    for mode, groups in changes.items():
        delta = {k: fsum(v) / cap for k, v in groups.items()}
        if abs(fsum(delta.values())) > 1e-10:
            raise ValueError("unbalanced provincial corrections")
        keep = all(direction(calls[k] + v) for k, v in delta.items())
        for k, v in delta.items():
            offsets[k][mode] = v if keep else 0
    return offsets


def replay(g, cal, lag, mapping, pairs):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        m = history(cal, w, lag)[-1]
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        groups = defaultdict(list)
        for k, j, _ in pairs.get(t, []):
            if (
                mapping[k] != mapping[j]
                or direction(calls[k]) * direction(calls[j]) != 1
            ):
                raise ValueError("invalid matched pair")
            groups[mapping[k]].append((k, j))
        moves = {}
        if groups:
            months = [add_months(m, i) for i in range(-5, 1)]
            if any(str(cal[d][0]) > w["issued_on"] for d in months):
                raise ValueError("late observation")
            lagged = {
                k: (prod(cal[d][1][k] for d in months) - 10**18) / 10**16 for k in calls
            }
            for edges in groups.values():
                moves.update(corrections(edges, calls, lagged))
        cells = {}
        for k, a in calls.items():
            values = predict(a, moves.get(k))
            signs = {b: direction(x) for b, x in values.items()}
            if any(bool(h) != bool(signs["A"]) for h in signs.values()):
                raise ValueError("coverage drift")
            c = w["cities"][k]
            cells[k] = {
                "forecast_pct": values,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append({"origin": t, "cities": cells, "moves": moves})
    return tape


def errors(seq, pairs, keys):
    changed = Counter()
    residuals = defaultdict(list)
    for w in seq:
        cells = w["cities"]
        for k in keys:
            c = cells[k]
            f = c["forecast_sign"]
            if f["A"] != f["P"]:
                changed[
                    "flat"
                    if not c["observed_sign"]
                    else "saved"
                    if f["P"] == c["observed_sign"]
                    else "lost"
                ] += 1
        for k, j, _ in pairs.get(w["origin"], []):
            if k not in keys:
                continue
            u, v = cells[k], cells[j]
            target = u["observed_pct"] - v["observed_pct"]
            for a in "APD":
                residuals[a].append(
                    abs(u["forecast_pct"][a] - v["forecast_pct"][a] - target)
                )
    return {
        "changes": dict(changed),
        "n": len(residuals["P"]),
        "mae": {a: mean(v) for a, v in residuals.items() if v},
    }
