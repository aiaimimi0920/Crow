"""Does a basket matched before the last quarter predict absolute as well as relative moves?"""

from collections import Counter
from decimal import Decimal
from math import fsum, prod
from statistics import fmean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_fernfold import panels
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month

SCALE = 8 * 10**12
KNOWN = ("2022-06", "2022-07", "2022-12", "2026-04")


def seats(dist):
    if len(dist) != 16:
        raise ValueError("need a complete fold")
    cut = sorted(dist.values())[5]
    left = 6 - sum(d < cut for d in dist.values())
    tied = sum(d == cut for d in dist.values())
    return cut, {k: tied if d < cut else left for k, d in dist.items() if d <= cut}


def features(ticks, f):
    num = int((Decimal(str(f)) * 10**12).to_integral_value()) * 8

    def quarter(d):
        return (prod(2 * v + d for v in ticks[-3:]) - 2000**3) * 10**5

    return num, quarter(0), quarter(1), quarter(-1)


def compare(k, d, weights, values):
    total = sum(weights.values())
    base = sum(w * values[j][0] for j, w in weights.items())
    diff = total * values[k][1] - sum(w * values[j][1] for j, w in weights.items())
    adverse = total * values[k][2 if d > 0 else 3] - sum(
        w * values[j][3 if d > 0 else 2] for j, w in weights.items()
    )
    return [v / (total * SCALE) for v in (base, diff, base + diff, base + adverse)]


def ballot(k, d, pools, ticks, values):
    groups = {}
    for name, keys in pools.items():
        if k in keys:
            continue
        if any(j not in values for j in keys):
            return None
        dist = {
            j: sum(
                (a - b) ** 2 for a, b in zip(ticks[k][:-3], ticks[j][:-3], strict=True)
            )
            for j in keys
        }
        cut, w = seats(dist)
        groups[name] = {
            "cut": cut,
            "weights": w,
            "near": compare(k, d, w, values),
            "full": compare(k, d, dict.fromkeys(keys, 1), values),
        }
    if len(groups) not in (2, 3):
        raise ValueError("wrong peer count")
    flags = "".join(
        a
        for a, key, i in (
            ("P", "near", 3),
            ("B", "full", 3),
            ("C", "near", 2),
            ("D", "near", 0),
        )
        if all(d * z[key][i] < 0 for z in groups.values())
    )
    return groups, flags


def plan(g, s, tape, cal, pools):
    rows = []
    for i, (t, day, cells) in enumerate(tape[19:], 19):
        m = history(cal, g["windows"][i], 2 if s == "initial" else 1)[-1]
        ms = [add_months(m, j) for j in range(-38, 1)]
        if ms[0] < min(cal):
            continue
        if len(cells) != 68 or any(str(cal[j][0]) > day for j in ms):
            raise ValueError("incomplete market or future prices")
        ticks = {k: [cal[j][1].get(k) for j in ms] for k in cells}
        values = {
            k: features(v, cells[k]["R"]) for k, v in ticks.items() if None not in v
        }
        for k in sorted(values):
            f = cells[k]["R"]
            d = direction(f)
            if not d:
                continue
            result = ballot(k, d, pools, ticks, values)
            if result is None:
                continue
            groups, flags = result
            if flags and direction(-f / 2) != -d:
                raise ValueError("lost coverage")
            rows.append(
                {
                    "origin": t,
                    "stage": s,
                    "month": str(m)[:7],
                    "issued": day,
                    "city": k,
                    "R": f,
                    "h": d,
                    "folds": groups,
                    "actions": flags,
                }
            )
    return rows


def settle_baskets(rows, pools, targets, cal):
    settle(rows, targets, cal)
    for r in rows:
        t = r["origin"]
        r["y"] = targets[t, r["city"]][0]
        for name, z in r["folds"].items():
            w = z["weights"]
            z["outcomes"] = [
                fsum(v * targets[t, k][0] for k, v in w.items()) / sum(w.values()),
                fmean(targets[t, k][0] for k in pools[name]),
            ]


def measures(rows, key):
    values = []
    for r in rows:
        y, f = r["y"], r["R"]
        stats = []
        for z in r["folds"].values():
            m, x, v, _ = z[key]
            u = z["outcomes"][int(key == "full")]
            stats.append(
                (
                    abs(x),
                    abs(y - u - x),
                    abs(y - u),
                    abs(y - u - f + m),
                    abs(y - v),
                    abs(y - m),
                    abs(y - f),
                    v,
                )
            )
        *errors, level = map(fmean, zip(*stats, strict=True))
        values.append([*errors, abs(y - level), int(direction(level) == direction(y))])
    names = (
        "track",
        "gap",
        "flat",
        "local",
        "value",
        "market",
        "R",
        "ensemble",
        "hit_rate",
    )
    return (
        dict(zip(names, map(fmean, zip(*values, strict=True)), strict=True))
        if values
        else {}
    )


def attribution(rows, a):
    key = "full" if a == "B" else "near"
    counts = Counter()
    halved = []
    for r in rows:
        if a not in r["actions"]:
            continue
        folds = r["folds"].values()
        x = fmean(z[key][1] for z in folds)
        actual = r["y"] - fmean(z["outcomes"][int(key == "full")] for z in folds)
        counts[f"{int(direction(x) == direction(actual))},{int(r['net'] > 0)}"] += 1
        halved.append(r["half"])
    return {"pairs": dict(counts), "half": fsum(halved)}


def outside(t):
    return all(not month(t, -5) <= u <= month(t, 5) for u in KNOWN)


def assess(seq, keys, targets, rows, prior):
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = evaluate(seq[i:], keys, targets, part)
        if any(v["scores"][a] != prior[tag]["scores"][a] for a in "JR"):
            raise ValueError("different baseline")
        v["previous"] = prior[tag]["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["attribution"] = {a: attribution(part, a) for a in "PBCD"}
        v["eligible"] = len(part)
        v["errors"] = {a: measures(part, a) for a in ("near", "full")}
    q["outside"] = evaluate(
        [v for v in seq if outside(v[0])],
        keys,
        targets,
        [r for r in rows if outside(r["origin"])],
    )
    return q


def qualify(q):
    if (
        not passes(q)
        or q["outside"]["scores"]["P"]["hits"] <= q["outside"]["scores"]["R"]["hits"]
    ):
        return False
    for tag in ("all", "recent"):
        v = q[tag]["scores"]
        for a in "BD":
            if (
                v["P"]["hits"] <= v[a]["hits"]
                or v["P"]["coverage"] < v[a]["coverage"]
                or v["P"]["mae"] > v[a]["mae"]
            ):
                return False
    return True


def replay(panel, old, cal, previous):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        pools = panels(g["groups"])
        pools.pop("simple")
        rows = plan(g, s, tape, cal, pools)
        targets = labels(g["windows"], cal)
        settle_baskets(rows, pools, targets, cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            data = [r for r in rows if r["city"] in keys]
            z[group] = assess(seq, keys, targets, data, previous[s][group])
    for group in GROUPS:
        pair = dedup([r for z in out.values() for r in z[group]["ledger"]], "P")
        for z in out.values():
            q = z[group]
            q["paired"] = pair
            z["checks"][group] = qualify(q)
    return out
