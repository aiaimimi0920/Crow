"""Rolling estimates for a one-month rebound and a six-month rise, with disjoint donors."""

from collections import defaultdict
from datetime import date
from math import fsum, prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure, qualifies


def features(ticks, city, donors):
    peers = donors - {city}
    if not peers:
        raise ValueError("empty donors")
    v = [(a - 1000) / 5 for a in ticks[city]]
    now = sum(ticks[k][-1] > 1000 for k in peers)
    before = sum(ticks[k][-2] > 1000 for k in peers)
    return [
        1,
        v[-1],
        v[-2],
        fsum(v[-4:-1]) / 3,
        fsum(map(abs, v[:-1])) / 5,
        sum(ticks[k][-1] - 1000 for k in peers) / (5 * len(peers)),
        now / len(peers),
        (now - before) / len(peers),
    ]


def history(cal, keys):
    for m in sorted(cal):
        day = cal[m][0]
        months = [add_months(m, i) for i in range(-5, 1)]
        if any(t not in cal or not keys <= cal[t][1].keys() for t in months):
            continue
        if any(cal[t][0] > day for t in months):
            raise ValueError("inverted release")
        yield m, {k: [cal[t][1][k] for t in months] for k in sorted(keys)}


def fit(samples):
    months = {v[0] for v in samples}
    if len(months) < 12 or len(samples) < 60:
        return None
    x = np.array([v[1] for v in samples], dtype=float)
    y = np.array([v[2] for v in samples], dtype=float)
    ridge = np.eye(x.shape[1]) * 8
    ridge[0, 0] = 0
    beta = np.linalg.solve(x.T @ x + ridge, x.T @ y)
    if not np.isfinite(beta).all():
        raise ValueError("invalid coefficients")
    return {
        "n": len(samples),
        "months": len(months),
        "last": str(max(months))[:7],
        "base": float(y.mean()),
        "beta": beta.tolist(),
    }


def model_at(cal, archive, m, lag):
    short = []
    long = []
    horizon = 6 + lag
    for u, examples in archive.items():
        end = add_months(u, horizon)
        next_month = add_months(u, 1)
        if next_month > m:
            raise ValueError("non-past training example")
        if cal[next_month][0] > cal[m][0]:
            raise ValueError("late short label")
        for k, x in examples:
            y = cal[next_month][1][k]
            short.append((u, x, (cal[u][1][k] * y > 1000000, y > 1000)))
        if end > m:
            continue
        months = [add_months(u, j) for j in range(lag + 1, horizon + 1)]
        if any(cal[t][0] > cal[m][0] for t in months):
            raise ValueError("late long label")
        for k, x in examples:
            long.append((u, x, prod(cal[t][1][k] for t in months) > 1000**6))
    return {
        "P": fit([(u, x, y[0]) for u, x, y in short]),
        "B": fit([(u, x, y[1]) for u, x, y in short]),
        "C": fit(long),
    }


def predict(models, x):
    probs = {}
    for key, model in models.items():
        if model is not None:
            value = fsum(a * b for a, b in zip(model["beta"], x, strict=True))
            probs[key] = {"prob": min(max(value, 0), 1), "base": model["base"]}
    flags = "".join(k for k in "PBC" if k in probs and probs[k]["prob"] > 0.5)
    return probs, flags + ("D" if "P" in flags and "C" in flags else "")


def walk(cal, keys, donors, queries, lag):
    archive = {}
    decisions = {}
    fits = {}
    for m, ticks in history(cal, keys):
        if m > max(queries):
            break
        if m in queries:
            models = model_at(cal, archive, m, lag)
            fits[str(m)[:7]] = models
            for k in sorted(queries[m]):
                if k in donors:
                    raise ValueError("own city in training pool")
                if ticks[k][-1] >= 1000:
                    continue
                x = features(ticks, k, donors)
                probs, flags = predict(models, x)
                decisions[m, k] = {"actions": flags, "x": x, "models": probs}
        archive[m] = [
            (k, features(ticks, k, donors))
            for k in sorted(donors)
            if ticks[k][-1] < 1000
        ]
    return decisions, fits


def auc(data):
    pos = [v for v, y in data if y]
    neg = [v for v, y in data if not y]
    if not pos or not neg:
        return None
    return sum((p > n) + 0.5 * (p == n) for p in pos for n in neg) / (
        len(pos) * len(neg)
    )


def diagnostics(rows):
    result = {}
    for a in "PBC":
        sample = [r for r in rows if a in r["models"]]
        values = [r["models"][a]["prob"] for r in sample]
        truth = [r["truth"][a] for r in sample]
        result[a] = {
            "n": len(sample),
            "actual": sum(truth),
            "captured": sum(y and p > 0.5 for p, y in zip(values, truth, strict=True)),
            "low": min(values, default=None),
            "high": max(values, default=None),
            "auc": auc(list(zip(values, truth, strict=True))),
            **{
                metric: fsum(
                    (r["models"][a][metric] - r["truth"][a]) ** 2 for r in sample
                )
                / len(sample)
                if sample
                else None
                for metric in ("prob", "base")
            },
        }
    paired = [r for r in rows if len(r["models"]) == 3]
    result["paired"] = {
        "n": len(paired),
        **{
            a: auc(
                [
                    (
                        r["models"][a]["prob"] if a != "tick" else r["x"][1],
                        r["truth"]["C"],
                    )
                    for r in paired
                ]
            )
            for a in ("P", "B", "C", "tick")
        },
    }
    return result


def describe(rows, last):
    return {
        "audit": {a: pressure(rows, a, last) for a in "PBCD"},
        "quality": diagnostics(rows),
        "fresh": pressure([r for r in rows if not r["prior"]], "P", last),
    }


def study(g, stage, cal, old, parent):
    tape = calls(g, old, stage, cal)
    lag = 2 if stage == "initial" else 1
    keys = set(g["groups"]["joint"]) | set(g["groups"]["market16"])
    if len(keys) != 68:
        raise ValueError("incomplete panel")
    out = {"checks": {"independent": False}, "fits": {}}
    decisions = {}
    for donors, tests in (
        ("other48", ("primary", "market16")),
        ("market16", ("other48",)),
    ):
        queries = defaultdict(set)
        for key in tests:
            for q in parent[key]["ledger"]:
                m = date.fromisoformat(q["month"] + "-01")
                if str(cal[m][0]) > q["issued"] or add_months(
                    m, lag
                ) != date.fromisoformat(q["origin"]).replace(day=1):
                    raise ValueError("wrong feature clock")
                queries[m].add(q["city"])
        pred, out["fits"][donors] = walk(
            cal, keys, set(g["groups"][donors]), queries, lag
        )
        decisions.update(pred)
    targets = labels(g["windows"], cal)
    pooled = []
    for key in GROUPS:
        ref = parent[key]
        rows = []
        for q in ref["ledger"]:
            m = date.fromisoformat(q["month"] + "-01")
            k = q["city"]
            d = decisions.get((m, k), {"models": {}, "x": None, "actions": ""})
            ticks = q["hindsight_only"]
            truth = {"P": ticks["reclaim"], "B": ticks["next_up"], "C": q["net"] > 0}
            rows.append(
                {
                    **{
                        j: q[j]
                        for j in (
                            "origin",
                            "issued",
                            "city",
                            "month",
                            "net",
                            "delta",
                            "adverse",
                            "prior",
                            "h",
                        )
                    },
                    **d,
                    "truth": truth,
                }
            )
        pooled.extend(rows)
        z = out[key] = describe(rows, tape[-5][0])
        z["ledger"] = rows
        for tag, i in (("all", 0 if key == "primary" else 19), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= tape[i][0]]
            r = z[tag] = evaluate(tape[i:], g["groups"][key], targets, subset)
            if any(r["scores"][a] != ref[tag]["scores"][a] for a in "JAR"):
                raise ValueError("changed reference scores")
        p = z["quality"]["P"]
        out["checks"][key] = (
            qualifies(z, "P")
            and z["fresh"]["net"] > 0
            and p["n"] > 0
            and p["prob"] < p["base"]
        )
    out["pooled"] = describe(pooled, tape[-5][0])
    return out


def replay(panel, old, cal, parent):
    return {s: study(g, s, cal, old[s], parent[s]) for s, g in panel.items()}
