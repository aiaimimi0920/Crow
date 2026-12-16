"""Overlay size-confirmed local surprises on the frozen capped forecasts."""

from collections import Counter
from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_chainbox import certain
from .city_resale_dipcap import prepare
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthgap import compare, features, outside
from .city_resale_turnfern import settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def signals(k, d, folds, prices, calls):
    used = {k}.union(*(v["weights"] for v in folds.values()))
    if any(None in p[j] for p in prices for j in used):
        return None
    data = {}
    for i in range(3):
        values = {j: features([p[j][i] for p in prices], calls[j]["R"]) for j in used}
        for name, v in folds.items():
            val = compare(k, d, v["weights"], values)
            if val[0] != v["near"][0]:
                raise ValueError("changed market")
            data.setdefault(name, []).append(val[2:])
    return data


def flags(d, data):
    if data is None:
        return "B" if d < 0 else ""
    aligned, stress = [
        all(d * z[i] < 0 for rows in data.values() for z in rows) for i in (0, 1)
    ]
    if d > 0:
        return "C" if aligned else ""
    return (
        ("P" if aligned else "")
        + "B"
        + ("C" if aligned else "")
        + ("D" if stress else "")
    )


def plan(seq, turn, gap, bands, cal, market):
    rows = []
    issued = dict(seq)
    for a, b in zip(turn["ledger"], gap["ledger"], strict=True):
        if any(a[j] != b[j] for j in ("origin", "city", "month", "R", "issued")):
            raise ValueError("unpaired rows")
        if "P" not in a["actions"]:
            continue
        t, k = a["origin"], a["city"]
        d = a["h"]
        v = issued[t][k]
        m = date.fromisoformat(a["month"] + "-01")
        ms = [add_months(m, j) for j in (-2, -1, 0)]
        if any(str(cal[j][0]) > a["issued"] for j in ms) or v["R"] != a["R"]:
            raise ValueError("not available")
        data = signals(k, d, b["folds"], [bands[j] for j in ms], market[t])
        overlap = direction(v["P"]) != d
        mask = flags(d, data)
        r = {j: a[j] for j in ("city", "origin", "issued", "month", "stage", "R", "h")}
        r.update(
            cap=v["P"],
            values=data,
            overlap=overlap,
            mask=mask,
            actions="" if overlap else mask,
        )
        rows.append(r)
    return rows


def joint(r, bounds):
    m = month(r["origin"], 6)
    if m not in bounds:
        return "short"
    item = bounds[m][r["city"]]
    if item is None:
        return "conflict"
    v = certain(item[2]["joint"])
    return "uncertain" if not v else "saved" if v != r["h"] else "lost"


def report(seq, keys, rows, targets):
    cells = [(v[k], targets[t, k][0]) for t, v in seq for k in keys]
    n = len(cells)
    scores = {}
    for j in ("J", "R", "cap"):
        a = "P" if j == "cap" else j
        scores[j] = {
            "hits": sum(direction(v[a]) == direction(y) for v, y in cells),
            "coverage": sum(bool(direction(v[a])) for v, _ in cells),
            "mae": fsum(abs(v[a] - y) for v, y in cells) / n,
        }
    base = scores["cap"]
    stats = {}
    for a in "PBCD":
        active = [r for r in rows if a in r["actions"]]
        scores[a] = {
            "hits": base["hits"] + sum(r["net"] for r in active),
            "coverage": base["coverage"],
            "mae": base["mae"] + fsum(r["delta"] for r in active) / n,
        }
        stats[a] = {
            "overlap": sum(r["overlap"] and a in r["mask"] for r in rows),
            "joint": dict(Counter(r["joint"] for r in active)),
            "same": fsum(r["half"] for r in active),
            "reverse": fsum(r["reverse"] for r in active),
        }
    return {"n": n, "scores": scores, "stats": stats}


def assess(seq, keys, rows, targets, prior, cal, bounds):
    settle(rows, targets, cal)
    for r in rows:
        y = targets[r["origin"], r["city"]][0]
        r["joint"] = joint(r, bounds)
        base = abs(r["cap"] - y)
        r.update(
            delta=abs(-r["R"] / 2 - y) - base,
            half=abs(r["R"] / 2 - y) - base,
            reverse=abs(-r["cap"] - y) - base,
        )
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = report(seq[i:], keys, part, targets)
        for a in ("J", "R", "cap"):
            expected = prior[tag]["previous"] if a == "cap" else prior[tag]["scores"][a]
            if any(x != expected[j] for j, x in v["scores"][a].items()):
                raise ValueError("changed comparison")
        v["previous"] = prior[tag]["scores"]["P"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
    q["outside"] = report(
        [v for v in seq if outside(v[0])],
        keys,
        [r for r in rows if outside(r["origin"])],
        targets,
    )
    q["other"] = report(
        seq,
        [k for k in keys if k != "北京"],
        [r for r in rows if r["city"] != "北京"],
        targets,
    )
    return q


def passes(q):
    if any(
        q[tag]["scores"]["P"]["hits"] <= q[tag]["scores"]["cap"]["hits"]
        for tag in ("outside", "other")
    ):
        return False
    for tag in ("all", "recent"):
        v = q[tag]
        a = v["scores"]["P"]
        for b in (v["previous"], *(v["scores"][j] for j in ("J", "R", "B", "cap"))):
            if (
                a["hits"] <= b["hits"]
                or a["mae"] > b["mae"]
                or a["coverage"] < b["coverage"]
            ):
                return False
    p = q["all"]["audit"]["P"]
    return (
        min(
            p["drop_six"],
            p["drop_city"],
            p["early"],
            p["adverse"],
            q["paired"]["unique"][1],
            q["paired"]["spaced"][1],
        )
        > 0
    )


def replay(panel, old, cal, turn, gap, span, mirror, bands, bounds):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        z = out[s] = {"checks": {"independent": False}}
        planned = {}
        for group in GROUPS:
            keys = g["groups"][group]
            seq = prepare(
                tape if group == "primary" else tape[19:],
                keys,
                span[s][group],
                mirror[s][group],
            )
            rows = plan(
                seq,
                turn[s][group],
                gap[s][group],
                bands,
                cal,
                {t: cells for t, _, cells in tape},
            )
            planned[group] = seq, keys, rows
        targets = labels(g["windows"], cal)
        for group, args in planned.items():
            z[group] = assess(*args, targets, turn[s][group], cal, bounds)
    for group in GROUPS:
        pair = dedup([r for z in out.values() for r in z[group]["ledger"]], "P")
        for z in out.values():
            q = z[group]
            q["paired"] = pair
            z["checks"][group] = passes(q)
    return out
