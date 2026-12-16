"""Cross local selection and peer voting without blending forecasts across models."""

from collections import Counter
from datetime import date
from itertools import product
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_era as era
from .city_direction import direction
from .city_resale_dipbalance import support
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .run_city_early_cross import cold

MODELS = "JARU"


def editions(panel, old, cal, fixed):
    series = {}
    for s, g in panel.items():
        series[s] = calls(g, old[s], s, cal)
        for (_, _, cells), w in zip(series[s], g["windows"], strict=True):
            periods = history(cal, w, 2 if s == "initial" else 1)
            if fixed:
                cells.clear()
                cells.update({k: {} for k in era.ALL})
            for k, v in cells.items():
                v["U"] = cold([cal[m][1][k] for m in periods])
    return series


def turn(a, b, c):
    return c if c and a == b == -c else 0


def choose(triple, pools, ticks, models):
    names = set.union(*pools)
    if not all(names <= row.keys() for row in triple):
        return {}
    votes = {
        m: {k: turn(*(direction(x[k][m]) for x in triple)) for k in names}
        for m in models
    }
    decisions = {}
    for k in sorted(names):
        if ticks[k] > 998:
            continue
        selected = [m for m in models if votes[m][k] == -1]
        if not selected:
            continue
        ballots = {}
        for m, v in votes.items():
            net = [sum(v[j] for j in pool if j != k) for pool in pools]
            n = sum(bool(v[j]) for j in names if j != k)
            if support(net, n):
                ballots[m] = [*net, n]
        if ballots:
            decisions[k] = {"local": selected, "ballots": ballots}
    return decisions


def prepare(series, pools, cal, models):
    earlier = None
    last = None
    prior = None
    planned = {}
    for (t, a, initial), (u, b, revision) in zip(
        series["initial"], series["revision"], strict=True
    ):
        m = date.fromisoformat(t).replace(day=1)
        if (
            t != u
            or not (t == a < b)
            or (last and (last >= a or add_months(m, -1) != prior))
        ):
            raise ValueError("non-consecutive editions")
        if earlier is not None:
            ticks = cal[add_months(m, -1)][1]
            for k, r in choose(
                (earlier, initial, revision), pools, ticks, models
            ).items():
                planned[t, k] = r
        earlier, last, prior = revision, b, m
    return planned


def evaluate(tape, keys, plans, cal, models):
    truth = {}
    entries = []
    for t, _, cells in tape:
        m = date.fromisoformat(t).replace(day=1)
        for k in keys:
            v = [cal[add_months(m, i)][1][k] for i in range(1, 7)]
            y = truth[t, k] = (prod(v) - 10**18) / 10**16
            r = plans.get((t, k))
            if r:
                entries.append(
                    {
                        "origin": t,
                        "city": k,
                        **r,
                        "net": direction(y),
                        "adverse": direction(prod(2 * x - 1 for x in v) - 2000**6),
                        "delete": direction(prod(sorted(v)[:-1]) - 1000**5),
                    }
                )
    n = len(truth)
    data = {
        m: {(t, k): cells[k][m] for t, _, cells in tape for k in keys} for m in models
    }

    def stats(values):
        return {
            "hits": sum(
                direction(v) == direction(truth[key]) for key, v in values.items()
            ),
            "coverage": sum(direction(v) != 0 for v in values.values()),
            "mae": fsum(abs(v - truth[key]) for key, v in values.items()) / n,
        }

    base = {m: stats(values) for m, values in data.items()}
    scores = {}
    for a, b in product(models, repeat=2):
        subset = [r for r in entries if a in r["local"] and b in r["ballots"]]
        values = data[a].copy()
        months = Counter()
        for r in subset:
            key = r["origin"], r["city"]
            values[key] = -values[key] / 2
            if direction(values[key]) != 1:
                raise ValueError("direction coverage changed")
            for i in range(6):
                months[str(add_months(date.fromisoformat(key[0]), -i))] += r["net"]
        net = sum(r["net"] for r in subset)
        q = scores[a + b] = {
            **stats(values),
            "actions": len(subset),
            "net": net,
            "adverse": sum(r["adverse"] for r in subset),
            "delete": sum(r["delete"] for r in subset),
            "drop_six": net - max([0, *months.values()]),
        }
        if q["hits"] != base[a]["hits"] + net or q["coverage"] != base[a]["coverage"]:
            raise ValueError("mismatched action delta")
        if a == "R":
            for name, keep, exclude in (("added", b, "R"), ("lost", "R", b)):
                diffs = [
                    r["net"]
                    for r in entries
                    if "R" in r["local"]
                    and keep in r["ballots"]
                    and exclude not in r["ballots"]
                ]
                q[name] = [len(diffs), sum(diffs)]
    return {"n": n, "base": base, "scores": scores, "ledger": entries}


def passes(q):
    u = q["scores"]["UU"]
    return (
        min(u[k] for k in ("net", "adverse", "delete", "drop_six")) > 0
        and u["mae"] < q["base"]["U"]["mae"]
    )


def replay(panel, old, cal, parent):
    g = panel["revision"]
    labels(g["windows"], cal)
    result = {"checks": {"independent": False}}
    for fixed, models in ((False, MODELS), (True, "U")):
        pools = (
            [set(era.MAIN), set(era.PEERS)]
            if fixed
            else [set(g["groups"][j]) for j in ("joint", "market16")]
        )
        series = editions(panel, old, cal, fixed)
        planned = prepare(series, pools, cal, models)
        tape = series["revision"]
        groups = era.GROUPS if fixed else {j: g["groups"][j] for j in GROUPS}
        tag = "fixed" if fixed else "full"
        z = result[tag] = {}
        for key, members in groups.items():
            parts = (
                {"early": tape[:9], "bridge": tape[9:19], "later": tape[19:]}
                if fixed
                else {
                    "all": tape if key == "primary" else tape[19:],
                    "recent": tape[-70:],
                }
            )
            z[key] = {}
            for period, seq in parts.items():
                q = z[key][period] = evaluate(seq, members, planned, cal, models)
                if fixed:
                    continue
                prev = parent["revision"][key]
                base = prev[period]["scores"]
                expected = {
                    (r["origin"], r["city"])
                    for r in prev["ledger"]
                    if "P" in r["actions"] and r["origin"] >= seq[0][0]
                }
                found = {
                    (r["origin"], r["city"])
                    for r in q["ledger"]
                    if "R" in r["local"] and "R" in r["ballots"]
                }
                if (
                    found != expected
                    or any(q["base"][a] != base[a] for a in "JAR")
                    or abs(q["scores"]["RR"]["mae"] - base["P"]["mae"]) > 1e-10
                ):
                    raise ValueError("different baseline or support")
            result["checks"][tag + "_" + key] = all(passes(q) for q in z[key].values())
    return {"revision": result}
