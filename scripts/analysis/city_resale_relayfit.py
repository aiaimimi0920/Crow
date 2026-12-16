"""Cross-cohort calibration of confirmation observed before the current print."""

from collections import defaultdict
from datetime import date
from statistics import mean

import numpy as np

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import month_counts, summarize
from .city_pmi_once import prices
from .city_resale_identity import histories
from .city_resale_relay import stress, trend, turn

COLS = {
    "S": range(8),
    "L": range(4),
    "M": range(6),
    "C": (0, 1, 2, 3, 4, 5, 8, 9),
    "D": range(10),
    "B": (0, 1, 2, 3, 4, 5, 7),
}
CONTROLS = "LMCDBH"
PAIRS = (
    tuple("S-" + k for k in "AN" + CONTROLS)
    + tuple(k + "-A" for k in CONTROLS)
    + ("J-W", "W-A", "J-A", "G-A", "G-S")
)


def follow(tapes, side, end):
    votes = []
    for ticks in tapes:
        for j in range(3, end):
            if turn(ticks, j) == side:
                votes.append(trend(ticks[j + 1 : end + 1]))
                break
    return [sum(votes) / (len(votes) + 3), len(votes) / len(tapes)]


def signals(row, book):
    m = date.fromisoformat(row["reference_month"] + "-01")
    start = min(book)
    if (m.year - start.year) * 12 + m.month - start.month < 6:
        return {}
    tapes = {k: prices(book, m, k, 7, row["issued_on"]) for k in row["cities"]}
    result = {}
    for k, ticks in tapes.items():
        side = turn(ticks, 6)
        if side:
            others = [z for city, z in tapes.items() if city != k]
            net = [mean(direction(v[j] - 1000) for v in others) for j in (5, 6)]
            result[k] = [side, *net, *follow(others, side, 5), *follow(others, side, 6)]
    return result


def vector(a, signal):
    s = direction(a)
    if not s or not signal:
        return None
    side, last, now, early, n, full, total = signal
    return [
        1,
        s,
        abs(a) / (1 + abs(a)),
        s * side,
        s * last,
        s * now,
        s * early,
        n,
        s * full,
        total,
    ]


class Fit:
    def __init__(self):
        self.xx = np.diag([0.0] + [12.0] * 9)
        self.xy = np.zeros((10, 3))
        self.n = 0
        self.beta = None

    def add(self, rows):
        if not rows:
            return
        x, y = map(np.asarray, zip(*rows, strict=True))
        self.xx += x.T @ x / len(x)
        self.xy += x.T @ y / len(x)
        self.n += 1
        self.beta = None

    def predict(self, x):
        if x is None or self.n < 36:
            return None
        if self.beta is None:
            self.beta = {}
            for arm, cols in COLS.items():
                self.beta[arm] = np.linalg.solve(
                    self.xx[np.ix_(cols, cols)], self.xy[list(cols)]
                )
        return {
            k: (np.asarray(x)[list(COLS[k])] @ b).tolist() for k, b in self.beta.items()
        }


def settle(rows, ids, allowed, models):
    buckets = defaultdict(list)
    for k, c in rows.items():
        if c["x"] is None or ids[k] not in allowed:
            continue
        a = c["forecast_pct"]["A"]
        y = c["observed_pct"]
        e = abs(a - y)
        gain = [-direction(a) * direction(y), e - abs(-a / 2 - y), e - abs(1.5 * a - y)]
        for g in models:
            if g != ids[k]:
                buckets[g].append((c["x"], gain))
    for g, v in buckets.items():
        models[g].add(v)


def decide(a, w, est):
    f = dict.fromkeys("S" + CONTROLS + "G", a)
    f["J"] = w
    if not est:
        return f
    for k, v in est.items():
        if min(v[:2]) > 1e-10:
            f[k] = -a / 2
    if w == a:
        f["J"] = f["S"]
    f["H"] = -a / 2 if est["S"][0] > 1e-10 else a
    f["G"] = 1.5 * a if f["S"] == a and est["S"][2] > 1e-10 else f["S"]
    return f


def replay(rows, signal, ids, allowed):
    history = {g: Fit() for g in set(ids.values())}
    cursor = 0
    out = []
    for w, end in zip(rows, histories(rows), strict=True):
        if w["cities"].keys() != ids.keys():
            raise ValueError("unmatched groups")
        while cursor < end:
            settle(out[cursor]["cities"], ids, allowed, history)
            cursor += 1
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            x = vector(f["A"], signal[w["origin"]].get(k))
            model = history[ids[k]]
            est = model.predict(x)
            points = decide(f["A"], f["W"], est)
            cs[k] = {**project(c, {**f, **points}), "x": x, "n": model.n, "est": est}
        out.append({**w, "cities": cs})
    return out


def subset(rows, index):
    out = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            if t in index:
                cs[k] = index[t][k]
            else:
                if t >= min(index):
                    raise ValueError("missing cohort")
                f = c["forecast_pct"]
                cs[k] = {
                    **project(c, {**f, **decide(f["A"], f["W"], None)}),
                    "x": None,
                    "est": None,
                    "n": 0,
                }
        out.append({**w, "cities": cs})
    return out


def brier(rows):
    by = defaultdict(list)
    monthly = []
    ledger = []
    for w in rows:
        losses = []
        for k, c in w["cities"].items():
            if not c["est"]:
                continue
            s = c["forecast_sign"]
            hit = int(s["A"] == c["observed_sign"])
            err = {
                key: (max(0, min(1, (1 - v[0]) / 2)) - hit) ** 2
                for key, v in c["est"].items()
            }
            by["all"].append(err)
            by[str(c["x"][3])].append(err)
            losses.append(err)
            actions = "".join(j for j in "S" + CONTROLS if s[j] != s["A"])
            ledger.append([w["origin"], k, c["n"], actions, c["x"], c["est"]])
        monthly.append([len(losses), *(sum(v[j] for v in losses) for j in COLS)])
    summary = {
        g: {"n": len(seq), "loss": {k: mean(r[k] for r in seq) for k in COLS}}
        for g, seq in by.items()
    }
    active = [v for v in monthly if v[0]]
    avg = (
        {k: mean(v[i] / v[0] for v in active) for i, k in enumerate(COLS, 1)}
        if active
        else {}
    )
    days = tuple(w["origin"] for w in rows)
    ci = {}
    for length in (12, 24):
        draws = month_counts(days, length) @ np.array(monthly)
        d = draws[draws[:, 0] > 0]
        ci[length] = {
            "valid": len(d),
            "bounds": np.quantile(
                (d[:, 1] - d[:, 3]) / d[:, 0], [0.025, 0.975]
            ).tolist()
            if len(d)
            else None,
        }
    return {"by": summary, "monthly": avg, "intervals": ci, "ledger": ledger}


def evaluate(rows, prior):
    z = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        summary = summarize(seq, PAIRS)
        if any(summary["scores"][j] != prior[tag]["scores"][j] for j in "NAW"):
            raise ValueError("unmatched prior forecast")
        z[tag] = {**summary, "audit": {**stress(seq), "brier": brier(seq)}}
    return z


def accepted(result):
    for period in ("all", "recent"):
        z = result[period]
        for pair in ("S-A", "S-N", "J-W"):
            if z["pairs"][pair]["net"] <= 0 or z["pairs"][pair]["mae_delta_pp"] > 1e-10:
                return False
        groups = z["audit"]["brier"]["by"]
        if (
            "all" not in groups
            or groups["all"]["loss"]["S"] >= groups["all"]["loss"]["M"]
        ):
            return False
    full = result["all"]
    return (
        min(full["pairs"]["S-" + k]["net"] for k in CONTROLS) > 0
        and min(full["audit"][k] for k in ("outside", "drop_year", "drop12")) > 0
        and result["unique"]["net"] > 0
        and min(v["S-A"]["hit_delta_pp"][0] for v in full["intervals"].values()) > 0
        and all(
            v["bounds"] and v["bounds"][1] < 0
            for v in full["audit"]["brier"]["intervals"].values()
        )
    )
