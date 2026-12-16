"""Signed, out-of-cohort least absolute deviation scaling of the frozen calls."""

from collections import Counter, defaultdict
from datetime import date
from math import lcm

import numpy as np

from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_resale_identity import histories
from .city_resale_relay import turn

CONTROLS = "PRLTFHBJY"
PAIRS = (
    tuple("S-" + k for k in "XN" + CONTROLS)
    + tuple(k + "-X" for k in CONTROLS)
    + ("X-N", "A-N")
)


def bucket(a):
    return sum(abs(a) + 1e-12 >= x for x in (0.3, 1, 3))


def labels(a, pivot):
    b = bucket(a)
    return (("S", b), ("P", b, direction(a)), ("R", b, pivot), ("L",), ("T", pivot))


class Slope:
    def __init__(self):
        self.months = 0
        self.points = []
        self.denominator = 1
        self.latest = None

    def add(self, batch):
        if not batch:
            return
        # Retain exact monthly weights: 5 * (1/5) must tie a one-city month.
        for a, y in batch:
            num, den = abs(a).as_integer_ratio()
            den *= len(batch)
            self.denominator = lcm(self.denominator, den)
            self.points.append((y / a, num, den))
        self.months += 1
        self.latest = None

    def get(self):
        if self.months < 36:
            return 1.0
        if self.latest is None:
            weighted = sorted(
                (v, n * (self.denominator // d)) for v, n, d in self.points
            )
            target = sum(w for _, w in weighted)
            total = 0
            for value, weight in weighted:
                total += weight
                if 2 * total >= target:
                    self.latest = min(2.0, max(0.5, value))
                    break
        return self.latest


def train(cells, history, ids, allowed):
    by = defaultdict(list)
    for k, c in cells.items():
        a = c["forecast_pct"]["A"]
        if ids[k] not in allowed or c["pivot"] is None or not direction(a):
            continue
        for g in history:
            if g != ids[k]:
                for label in labels(a, c["pivot"]):
                    by[g, label].append((a, c["observed_pct"]))
    for (g, label), batch in by.items():
        history[g][label].add(batch)


def calibrate(a, x, pivot, pool):
    f = dict.fromkeys("SPRLTFHB", x)
    if a != x or not direction(a) or pivot is None:
        return f, None
    state = {}
    for label in labels(a, pivot):
        key = label[0]
        if key == "T" and not pivot:
            continue
        h = pool[label]
        f[key] = h.get() * a
        state[key] = (h.months, h.get())
    f["F"] = max(1.0, state["S"][1]) * a
    f["H"] = min(1.0, state["S"][1]) * a
    if state["S"][0] >= 36:
        f["B"] = 1.5 * a
    return f, state


def replay(rows, book, ids, allowed):
    history = {g: defaultdict(Slope) for g in set(ids.values())}
    start = min(book)
    cursor = 0
    out = []
    for row, end in zip(rows, histories(rows), strict=True):
        while cursor < end:
            train(out[cursor]["cities"], history, ids, allowed)
            cursor += 1
        m = date.fromisoformat(row["reference_month"] + "-01")
        available = (m.year - start.year) * 12 + m.month - start.month >= 6
        cs = {}
        for k, c in row["cities"].items():
            pivot = (
                bool(turn(prices(book, m, k, 7, row["issued_on"]), 6))
                if available
                else None
            )
            f = c["forecast_pct"]
            values, state = calibrate(f["A"], f["X"], pivot, history[ids[k]])
            cs[k] = {
                **project(c, {**f, **values}),
                "pivot": pivot,
                "state": state,
                "group": ids[k],
            }
        out.append({**row, "cities": cs})
    return out


def subset(rows, index):
    out = []
    for row in rows:
        t = row["origin"]
        cs = {}
        for k, c in row["cities"].items():
            if t in index:
                cs[k] = index[t][k]
            else:
                if t >= min(index):
                    raise ValueError("missing common month")
                f = c["forecast_pct"]
                cs[k] = {
                    **project(c, {**f, **dict.fromkeys("SPRLTFHB", f["X"])}),
                    "state": None,
                }
        out.append({**row, "cities": cs})
    return out


def audit(rows):
    tape = []
    by = defaultdict(list)
    years = Counter()
    cities = Counter()
    monthly = []
    records = {}
    cells = []
    for w in rows:
        total = 0.0
        for k, c in w["cities"].items():
            cells.append(c)
            f = c["forecast_pct"]
            if any(
                c["forecast_sign"][j] != c["forecast_sign"]["X"] for j in "S" + CONTROLS
            ):
                raise ValueError("changed X direction")
            if c["state"] is not None:
                for label in labels(f["A"], c["pivot"]):
                    if label[0] in c["state"]:
                        records[w["origin"], c["group"], label] = c["state"][label[0]]
            if f["S"] == f["X"]:
                continue
            gain = error(c, "X") - error(c, "S")
            total += gain
            years[w["reference_month"][:4]] += gain
            cities[k] += gain
            tape.append([w["issued_on"], w["reference_month"], k, w["origin"], gain])
            for group in (
                "all",
                "correct" if hit(c, "X") else "wrong",
                str(bucket(f["X"])),
                "turn" if c["pivot"] else "other",
            ):
                by[group].append(gain)
        monthly.append(total)
    net = sum(monthly)

    def risk(key):
        v = np.array([error(c, key) for c in cells])
        return {
            "p90": float(np.quantile(v, 0.9)),
            "rmse": float(np.sqrt(np.mean(v * v))),
        }

    return {
        "ledger": tape,
        "factors": [[t, g, key, n, b] for (t, g, key), (n, b) in records.items()],
        "by": {
            g: {"n": len(seq), "worse": sum(x < 0 for x in seq), "gain": sum(seq)}
            for g, seq in by.items()
        },
        "stress": {
            "outside": net - years["2023"],
            "drop_year": net - max([0, *years.values()]),
            "drop_city": net - max([0, *cities.values()]),
            "drop12": net
            - max([0] + [sum(monthly[i : i + 12]) for i in range(len(monthly) - 11)]),
        },
        "tails": {k: risk(k) for k in "SXN" + CONTROLS},
    }


def evaluate(rows, prior):
    results = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][j] != prior[tag]["scores"][j] for j in "NAXJY"):
            raise ValueError("unmatched prior forecast")
        results[tag] = {**z, "audit": audit(seq)}
    return results


def accepted(results):
    for tag in ("all", "recent"):
        z = results[tag]
        risk = z["audit"]["tails"]
        if (
            max(z["pairs"][k]["mae_delta_pp"] for k in ("S-X", "S-N")) >= 0
            or risk["S"]["rmse"] > risk["X"]["rmse"]
        ):
            return False
    full = results["all"]
    return (
        min(full["audit"]["stress"].values()) > 1e-10
        and results["unique"]["gain"] > 0
        and max(full["pairs"]["S-" + k]["mae_delta_pp"] for k in CONTROLS) < 0
        and max(v["S-X"]["mae_delta_pp"][1] for v in full["intervals"].values()) < 0
    )
