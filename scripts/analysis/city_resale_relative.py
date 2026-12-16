"""Learn market timing and within-month city differences in disjoint pools."""

from datetime import date

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_drift import moves, quiet
from .city_resale_identity import histories

ARMS = "NBDHRLP"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def features(book, keys, m, at):
    ticks = np.array([prices(book, m, k, 12, at) for k in keys])
    a = np.tanh((ticks - 1000) / 5)
    return np.column_stack(
        (a[:, -1], a[:, -3:-1].mean(1), a[:, -6:-3].mean(1), a[:, :-6].mean(1))
    )


def targets(book, keys, w, at):
    end = date.fromisoformat(w["target_month"] + "-01")
    if any(book[add_months(end, j)]["public_by_day"] >= at for j in range(-5, 1)):
        raise ValueError("unpublished training quarter")
    ticks = [prices(book, end, k, 6, at) for k in keys]
    return np.array([[moves(a[:3]), moves(a[3:]), moves(a)] for a in ticks])


def ridge(x, y, weight):
    return np.linalg.solve(x.T @ x + weight * np.eye(x.shape[1]), x.T @ y)


def separate(x, y, donors, test):
    mu = x.mean(1)
    avg = y.mean(1)
    common = ridge(np.column_stack((np.ones(len(mu)), mu)), avg, 1)
    relative = ridge(
        (x - mu[:, None]).reshape(-1, x.shape[2]),
        (y - avg[:, None]).reshape(-1, 3),
        x.shape[1],
    )
    center = donors.mean(0)
    return np.r_[1, center] @ common, (test - center) @ relative


def predict(x, y, donors, test):
    d, r = separate(x, y, donors, test)
    a, b = separate(x[:, :, :3], y, donors[:, :3], test[:, :3])
    return {
        "B": d + r,
        "D": np.broadcast_to(d, r.shape),
        "H": (d + r)[:, 2:],
        "R": r,
        "L": a + b,
        "P": d + np.roll(r, 1, axis=0),
    }


def calls(n, calm, signals, j):
    p = dict.fromkeys(ARMS, n)
    scores = {}
    s = direction(n)
    if calm and s and signals is not None:
        for arm, a in signals.items():
            score = float(min(-s * a[j, :2]))
            if direction(score) > 0:
                p[arm] = -n / 2
            scores[arm] = score
    return p, scores


def replay(windows, clock, book, ids, train):
    own, other = book
    keys = sorted(ids)
    donors = sorted(other[min(other)]["ticks"])
    if set(keys) & set(donors) or (set(keys) | set(donors)) & set(HOLDOUT_CITIES):
        raise ValueError("overlapping or reserved cities")
    schedule = [clock[w["origin"]] for w in windows]
    rows, x, y = [], [], []
    offset = 0
    for i, (w, h) in enumerate(zip(windows, histories(schedule), strict=True)):
        info = schedule[i]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        t = date.fromisoformat(w["origin"]).replace(day=1)
        gap = 1 if add_months(t, -1) == m else 2
        signals = None
        if add_months(m, -11) < max(min(own), min(other)):
            offset += 1
        else:
            now = features(other, donors, m, at)
            while offset + len(y) < h:
                y.append(targets(other, donors, schedule[offset + len(y)], at))
            if len(y) >= 36:
                signals = predict(
                    np.array(x[: len(y)]), np.array(y), now, features(own, keys, m, at)
                )
            x.append(now)
        cells = {}
        for j, k in enumerate(keys):
            c = w["cities"][k]
            calm = quiet(prices(own, m, k, 3, at))
            p, scores = calls(c["forecast_pct"]["N"], calm, signals, j)
            cells[k] = {
                **project(c, p),
                "risk": scores,
                "study": calm and i >= 39 + gap,
            }
        rows.append({"origin": w["origin"], "cities": cells})
    diagnose(rows, schedule, own, other, donors)
    return rows


def diagnose(rows, schedule, own, other, donors):
    for w, info in zip(rows, schedule, strict=True):
        end = date.fromisoformat(info["target_month"] + "-01")
        at = info["label_ready"]
        gap = 1 if str(add_months(end, -7))[:7] == info["reference_month"] else 2
        pool = [prices(other, end, k, 6, at) for k in donors]
        for k, c in w["cities"].items():
            if not (c["study"] or c["risk"]):
                continue
            ticks = prices(own, end, k, 6 + gap, at)
            s = c["forecast_sign"]["N"]
            c["both"] = bool(s) and moves(ticks[-6:-3]) == moves(ticks[-3:]) == -s
            if c["study"] and c["both"] and quiet(ticks):
                c["opposing"] = sum(
                    2 * sum(moves(r[j : j + 3]) == -s for r in pool) > len(pool)
                    for j in (0, 3)
                )


def audit(rows):
    paths = [0] * 3
    phases = [0] * 6
    pairs = eligible = 0
    wins = dict.fromkeys(ARMS[1:], 0)
    for w in rows:
        phase = (int(w["origin"][5:7]) - 1) % 6
        cells = list(w["cities"].values())
        for c in cells:
            if "opposing" in c:
                paths[c["opposing"]] += 1
            if not c.get("risk"):
                continue
            eligible += 1
            s = c["forecast_sign"]["N"]
            phases[phase] += int(c["forecast_sign"]["B"] == c["observed_sign"]) - int(
                s == c["observed_sign"]
            )
            if not c["both"]:
                continue
            for z in cells:
                if z.get("risk") and not z["both"] and z["forecast_sign"]["N"] == s:
                    pairs += 1
                    for a in wins:
                        wins[a] += 1 + direction(c["risk"][a] - z["risk"][a])
    return {
        "opposing_quarters": paths,
        "scored": eligible,
        "phases": phases,
        "pairs": pairs,
        "twice_wins": wins,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    diag = g["audit"]
    checks["selection"] = diag["twice_wins"]["B"] > diag["pairs"]
    checks["phases"] = min(diag["phases"]) > 0
    return {}
