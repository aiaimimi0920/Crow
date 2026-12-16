"""Cross-market first large month probabilities, with and without demand information."""

from datetime import date
from math import tanh

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_resale_demand import FIELDS
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = "NBDLCFR"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def demand(reports, w):
    r = latest(reports, w["origin"], w["issued_on"])
    if r is None or any(r[k] is None for k in FIELDS):
        return [0.0] * 4
    return [tanh((r[k] - r[FIELDS[-1]]) / 100) for k in FIELDS[:3]] + [1.0]


def tape(cal, keys, last, at, training=False):
    rows = [cal[add_months(last, j)] for j in (-2, -1, 0)]
    if any(
        r["public_by_day"] > at or training and r["public_by_day"] == at for r in rows
    ):
        raise ValueError("unpublished price")
    return np.array([[r["ticks"][k][0] - 1000 for r in rows] for k in keys])


def first(ticks):
    active = np.abs(ticks) >= 10
    return np.where(
        active.any(axis=1),
        np.sign(ticks[np.arange(len(ticks)), active.argmax(axis=1)]),
        0,
    )


def local(ticks):
    peak = np.max(abs(ticks), axis=1)
    return np.column_stack(
        (ticks[:, -1] / 10, ticks.mean(axis=1) / 10, peak / 10, peak >= 10)
    )


def design(pool, target, macro):
    donor = local(pool)
    x = donor if target is None else local(target)
    raw = donor[:, [0, 1, 3]]
    avg = (
        (raw.sum(0) - raw) / (len(raw) - 1)
        if target is None
        else np.tile(raw.mean(0), (len(x), 1))
    )
    return np.column_stack((np.ones(len(x)), x, avg, np.tile(macro, (len(x), 1))))


def probabilities(z):
    all_scores = np.column_stack((np.zeros(len(z)), z))
    e = np.exp(all_scores - all_scores.max(axis=1, keepdims=True))
    return e / e.sum(axis=1, keepdims=True)


def fit(x, y, unit):
    # Newton in class-major order, with backtracking on the penalized objective.
    b = np.zeros((2, x.shape[1]))
    target = np.column_stack((y == 1, y == -1))

    def cost(coef):
        z = x @ coef.T
        return float(
            np.sum(
                np.logaddexp(0, np.logaddexp(z[:, 0], z[:, 1]))
                - (z * target).sum(axis=1)
            )
            + unit * np.sum(coef**2) / 2
        )

    for _ in range(32):
        p = probabilities(x @ b.T)[:, 1:]
        grad = (p - target).T @ x + unit * b
        if np.max(abs(grad)) < 1e-9 * unit:
            return b

        def block(i, j, p=p):
            weights = p[:, i] * ((i == j) - p[:, j])
            return (x.T * weights) @ x

        cross = block(0, 1)
        h = np.block([[block(0, 0), cross], [cross.T, block(1, 1)]]) + unit * np.eye(
            b.size
        )
        step = np.linalg.solve(h, grad.ravel()).reshape(b.shape)
        start = cost(b)
        for j in range(24):
            trial = b - step * 2.0 ** (-j)
            if cost(trial) <= start + 1e-12 * len(x):
                b = trial
                break
        else:
            raise ArithmeticError("shock fit line search failed")
    raise ArithmeticError("shock fit failed")


def side(p):
    return direction(p[1] - p[2])


def decide(n, b, d, macro, recent):
    s = direction(n)
    against = side(b) * s < 0
    alarm = b[0] < 0.5 and against
    tests = {
        "B": alarm,
        "D": d[0] < 0.5 and side(d) * s < 0,
        "L": against,
        "C": against and max(b[1:]) > 0.5,
        "F": alarm and all(v * s < 0 for v in macro[:3]),
        "R": recent * s < 0,
    }
    return {"N": n, **{a: -n / 2 if q else n for a, q in tests.items()}}


def end(w):
    return add_months(date.fromisoformat(w["origin"]).replace(day=1), 3)


def stream(schedule, own, peers, keys, reports):
    donors = sorted(peers[min(peers)]["ticks"])
    if set(keys) & set(donors) or (set(keys) | set(donors)) & set(HOLDOUT_CITIES):
        raise ValueError("overlapping or reserved cities")
    xs, ys = [], []
    for w in schedule:
        m = date.fromisoformat(w["reference_month"] + "-01")
        at = w["issued_on"]
        while len(ys) < len(xs) and end(schedule[len(ys)]) < m:
            y = tape(peers, donors, end(schedule[len(ys)]), at, True)
            ys.append(first(y))
        pool = tape(peers, donors, m, at)
        macro = demand(reports, w)
        xs.append(design(pool, None, macro))
        if len(ys) < 36:
            yield None
            continue
        x, y = np.vstack(xs[: len(ys)]), np.concatenate(ys)
        target = tape(own, keys, m, at)
        now = design(pool, target, macro)
        out = {}
        for arm, width in (("D", 8), ("B", 12)):
            coef = fit(x[:, :width], y, len(donors))
            out[arm] = probabilities(now[:, :width] @ coef.T)
        yield {
            "p": out,
            "history": len(ys),
            "end": str(end(schedule[len(ys) - 1]))[:7],
            "prior": float(np.mean(y != 0)),
            "recent": first(target[:, ::-1]),
            "macro": macro,
        }


def replay(windows, clock, book, ids, train):
    own, peers, reports = book
    keys = sorted(ids)
    schedule = [clock[w["origin"]] for w in windows]
    rows = []
    for w, z in zip(windows, stream(schedule, own, peers, keys, reports), strict=True):
        cells = {}
        for j, k in enumerate(keys):
            c = w["cities"][k]
            n = c["forecast_pct"]["N"]
            p, detail = dict.fromkeys(ARMS, n), None
            if z is not None:
                b, d = z["p"]["B"][j], z["p"]["D"][j]
                r = int(z["recent"][j])
                p = decide(n, b, d, z["macro"], r)
                detail = {
                    "B": b,
                    "D": d,
                    "R": int(bool(r)),
                    "prior": z["prior"],
                    "complete": bool(z["macro"][-1]),
                    "history": z["history"],
                    "end": z["end"],
                }
            cells[k] = {**project(c, p), "risk": detail}
        rows.append({"origin": w["origin"], "cities": cells})
    for w in rows:
        truth = first(tape(own, keys, end(w), clock[w["origin"]]["label_ready"]))
        for k, t in zip(keys, truth, strict=True):
            if w["cities"][k]["risk"] is not None:
                w["cities"][k]["risk"]["truth"] = int(t)
    return rows


def quality(cells):
    records = [c["risk"] for c in cells]
    y = np.array([v["truth"] for v in records])
    result = {}
    for a in ("B", "D", "R", "prior"):
        p = np.array([r[a] for r in records])
        prob = 1 - p[:, 0] if a in ("B", "D") else p
        take = prob > 0.5
        tp = int(np.sum(take & (y != 0)))
        result[a] = {
            "brier": float(np.mean((prob - (y != 0)) ** 2)),
            "alerts": int(take.sum()),
            "true": tp,
            "precision": tp / int(take.sum()) if take.any() else None,
            "recall": tp / int(np.count_nonzero(y)) if y.any() else None,
        }
        if a in ("B", "D"):
            result[a].update(
                three=float(np.mean(np.sum((p - np.eye(3)[y]) ** 2, axis=1))),
                signed=sum(
                    side(r[a]) == r["truth"] != 0 for r in records if r[a][0] < 0.5
                ),
            )
    return result


def audit(rows):
    cs = [c for w in rows for c in w["cities"].values() if c.get("risk")]
    splits = {}
    for k in ("quiet", "same", "opposite"):
        batch = []
        for c in cs:
            n = c["forecast_sign"]["N"]
            y = c["risk"]["truth"]
            if not n or c["forecast_sign"]["B"] == n:
                continue
            if k == ("quiet" if not y else "same" if n == y else "opposite"):
                batch.append(c)
        splits[k] = paired(batch, "B", "N")
    path = {}
    for w in rows:
        v = next(iter(w["cities"].values())).get("risk")
        if v:
            path[w["origin"]] = [v["history"], v["end"], v["complete"]]
    return {
        "n": len(cs),
        "events": sum(c["risk"]["truth"] != 0 for c in cs),
        "quality": quality(cs),
        "changes": splits,
        "path": path,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]
    for a in "LCFR":
        checks["beat_" + a] = g["all"]["pairs"]["B-" + a]["net"] > 0
    for period in ("all", "recent"):
        q = g[period]["audit"]["quality"]
        checks["event_" + period] = all(
            q["B"]["brier"] < q[a]["brier"] for a in ("prior", "R", "D")
        )
    return {}
