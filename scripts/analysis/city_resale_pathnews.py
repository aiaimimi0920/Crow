"""Use matched changes, not repeated levels, to adjust a frozen reversal score."""

from collections import deque
from datetime import date
from math import prod

import numpy as np

from . import city_resale_origintrace as trace
from . import city_resale_pathrank as rank
from . import city_resale_pathrisk as risk
from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_votetwin import CLOCK


def change(old, new):
    a, b = old["value"], new["value"]
    if a is None or b is None:
        return 0
    if new["month"] < old["month"]:
        raise ValueError("report clock regressed")
    if new["month"] == old["month"]:
        if a != b:
            raise ValueError("same report changed")
        return 0
    return (b - a) / 2


def paired(before, after, pool, news):
    f, past = before
    g, now = after
    rows = []
    for k in sorted(pool.intersection(f, g)):
        h, support = g[k]
        if f[k][0] == h:
            delta = int(support == h) - int(f[k][1] == h)
            rows.append([delta, -h * news[0], -h * news[1], now[k] - past[k]])
    if not rows:
        return np.zeros((3, 4))
    data = np.array(rows)
    return data[:, :3].T @ data / len(rows)


def estimate(base, previous, h, news, beta):
    recent, b = base[1], base[3]
    x, y = -h * beta[1:] * news if previous == h else (0, 0)
    scores = {"recent": recent, "B": b}
    for a, v in (("C", x), ("D", y), ("P", x + y)):
        scores[a] = round(min(1.0, max(0.0, float(b + v))), 12)
    return {"scores": scores, "actions": "".join(a for a in "PBCD" if scores[a] > 0.5)}


def replay(panel, stage, cal, frozen, plans):
    g = panel[stage]
    seq = g["windows"]
    donors = set(g["groups"]["donors"] + g["groups"]["market16"])
    books = {k: deque(maxlen=35) for k in plans}
    cursor = 26
    archive = {}
    previous = {}
    prior = None
    tape = []
    for i, (w, parent) in enumerate(zip(seq, frozen, strict=True)):
        at = date.fromisoformat(w["issued_on"])
        days = history(cal, w, 2 if stage == "initial" else 1)
        f = {}
        news = None
        if i >= 26:
            old, new = frozen[i - 1]["report"], parent["report"]
            news = [change(old[k], new[k]) for k in ("sales", "credit")]
            for k, state in risk.states(panel, stage, i).items():
                if state:
                    move = direction(prod(cal[m][1][k] for m in days) - 10**9)
                    f[k] = (state[0], move)
            archive[i] = f, news
        while cursor < i and risk.ready(seq[cursor], days[-1], at, cal):
            past, shock = archive.pop(cursor)
            labels = rank.mature(seq[cursor], past, donors, cal, days[-1], at)
            if prior is not None:
                for name, (_, pool) in plans.items():
                    books[name].append(paired(prior, (past, labels), pool, shock))
            prior = past, labels
            cursor += 1
        last = cursor - 1 if cursor > 26 else None
        if parent["origin"] != w["origin"] or parent["last"] != last:
            raise ValueError("different maturity")
        active = len(books["protected"]) == 35
        if (f.keys() if active else set()) != parent["rows"].keys():
            raise ValueError("different scoring rows")
        fits = {}
        preds = {}
        if active:
            for name, (ids, pool) in plans.items():
                if pool.intersection(ids):
                    raise ValueError("training overlap")
                s = np.sum(books[name], axis=0)
                beta = np.linalg.solve(s[:, :3] + np.eye(3), s[:, 3])
                fits[name] = beta.tolist()
                for k in ids:
                    if k in f:
                        preds[k] = estimate(
                            parent["rows"][k],
                            previous.get(k, (None,))[0],
                            f[k][0],
                            news,
                            beta,
                        )
        cells = {}
        for k, c in w["cities"].items():
            v = preds.get(k)
            info = {"actions": v["actions"]} if v and v["actions"] else None
            cells[k] = dict(trace.apply(c, info), estimate=v)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "last": last,
                "news": news,
                "fits": fits,
            }
        )
        previous = f
    return tape
