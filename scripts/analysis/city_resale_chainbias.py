"""Calibrate signed error by two-quarter regime on disjoint, matured city folds."""

from collections import Counter, defaultdict, deque
from datetime import date
from math import copysign, fsum, prod
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_resale_chainbox import certain
from .city_resale_flatfill import history
from .city_resale_origintrace import clean
from .city_resale_pathquota import folds
from .city_resale_pathrisk import ready

ARMS = "APBCD"


def state(a, entry):
    if not direction(a) or not entry:
        return None
    return (direction(a), certain(entry[0]["joint"]), certain(entry[1]["joint"]))


def settle(w, states, pool, cal, m, at):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    dates = [add_months(t, j) for j in range(1, 7)]
    if dates[-1] >= m or any(cal[q][0] >= at for q in dates):
        raise ValueError("premature settlement")
    bins = defaultdict(list)
    for k in sorted(pool):
        key = states.get(k)
        if key:
            y = (prod(cal[q][1][k] for q in dates) - 10**18) / 10**16
            c = w["cities"][k]
            if abs(y - c["observed_pct"]) > 1e-10:
                raise ValueError("training return drift")
            for u in (key, key[:1]):
                bins[u].append(y - c["forecast_pct"]["A"])
    return {u: median(v) for u, v in bins.items()}


def offset(book, key):
    if not key or len(book) != 36:
        return None
    same = [r[key] for r in book if key in r]
    if len(same) < 6:
        return None
    broad = [r[key[:1]] for r in book if key[:1] in r]
    return {
        "n": len(same),
        "wide": len(broad),
        "local": median(same) / 2,
        "overall": median(broad) / 2,
    }


def predict(a, adjustment):
    if not adjustment:
        return dict.fromkeys(ARMS, a)
    p = a + adjustment["local"]
    d = a + adjustment["overall"]
    if not direction(p):
        p = a
    return {
        "A": a,
        "P": p,
        "B": copysign(a, p),
        "C": copysign(p, a),
        "D": d if direction(d) else a,
    }


def replay(g, cal, estimates, lag):
    seq = g["windows"]
    plans = folds(g["groups"])
    books = {j: deque(maxlen=36) for j in plans}
    cursor = next(i for i, w in enumerate(seq) if w["reference_month"] in estimates)
    pending = {}
    rows = []
    for i, w in enumerate(seq):
        at = date.fromisoformat(w["issued_on"])
        m = history(cal, w, lag)[-1]
        bounds = estimates.get(w["reference_month"], {})
        if bounds and max(cal[add_months(m, -j)][0] for j in range(24)) > at:
            raise ValueError("unavailable price window")
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        states = {k: state(a, bounds.get(k)) for k, a in calls.items()}
        if bounds:
            pending[i] = states
        while cursor < i and ready(seq[cursor], m, at, cal):
            previous = pending.pop(cursor)
            for name, (_, pool) in plans.items():
                books[name].append(settle(seq[cursor], previous, pool, cal, m, at))
            cursor += 1
        moves = {}
        for name, (keys, _) in plans.items():
            for k in keys:
                if correction := offset(books[name], states.get(k)):
                    moves[k] = correction
        cells = {}
        for k, a in calls.items():
            c = w["cities"][k]
            v = predict(a, moves.get(k))
            signs = {j: direction(x) for j, x in v.items()}
            if any(bool(h) != bool(signs["A"]) for h in signs.values()):
                raise ValueError("coverage drift")
            cells[k] = {
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
                "forecast_pct": v,
                "forecast_sign": signs,
            }
        rows.append(
            {
                "origin": w["origin"],
                "cities": cells,
                "moves": moves,
                "last": seq[cursor - 1]["origin"] if moves else None,
            }
        )
    return rows


def differences(c, a, b):
    f, h, y = c["forecast_pct"], c["forecast_sign"], c["observed_pct"]
    return (
        int(h[a] == direction(y)) - int(h[b] == direction(y)),
        abs(y - f[b]) - abs(y - f[a]),
    )


def paired(rows, keys, a, b):
    n = len(rows)
    monthly = np.array(
        [[differences(w["cities"][k], a, b) for k in keys] for w in rows]
    )
    years = Counter()
    for w, x in zip(rows, monthly, strict=True):
        years[w["origin"][:4]] += int(x[:, 0].sum())
    start = np.random.default_rng(20261216).integers(n, size=(4000, (n + 11) // 12))
    ids = ((start[:, :, None] + np.arange(12)) % n).reshape(4000, -1)[:, :n]
    change = monthly.mean(axis=1)
    interval = np.quantile(change[ids].mean(axis=1), [0.025, 0.975], axis=0)
    return {
        "net": sum(years.values()),
        "drop_year": sum(years.values()) - max(years.values()),
        "mean": change.mean(axis=0).tolist(),
        "ci": interval.tolist(),
    }


def metrics(rows, keys):
    cells = [w["cities"][k] for w in rows for k in keys]
    wrong = [c for c in cells if c["forecast_sign"]["A"] != c["observed_sign"]]
    return {
        "n": len(cells),
        "adjustable": sum(k in w["moves"] for w in rows for k in keys),
        "scores": {a: scores(cells, a) for a in ARMS},
        "wrong_delta": {
            a: -fsum(differences(c, a, "A")[1] for c in wrong) for a in "PBCD"
        },
        "changes": {
            a: sum(c["forecast_sign"][a] != c["forecast_sign"]["A"] for c in cells)
            for a in "PD"
        },
    }


def audit(rows, keys):
    z = {
        "all": metrics(rows, keys),
        "recent": metrics(rows[-70:], keys),
        "outside": metrics([w for w in rows if clean(w["origin"])], keys),
        "no_beijing": metrics(rows, [k for k in keys if k != "北京"]),
    }
    pairs = {a + b: paired(rows, keys, a, b) for a, b in ("PA", "PD", "CA")}
    good = all(min(*pairs[k]["ci"][0], pairs[k]["drop_year"]) > 0 for k in ("PA", "PD"))
    size = pairs["CA"]["ci"][0][1] > 0
    for part in z.values():
        q = part["scores"]
        good &= all(
            q["P"]["hits"] >= q[a]["hits"] and q["P"]["mae_pp"] <= q[a]["mae_pp"]
            for a in "AD"
        )
        size &= q["C"]["mae_pp"] <= q["A"]["mae_pp"] and part["wrong_delta"]["C"] <= 0
    return dict(z, pairs=pairs, direction_ok=good, size_ok=size)
