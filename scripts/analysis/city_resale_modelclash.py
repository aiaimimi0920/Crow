"""Out-of-group forecast selection, restricted to strict sign disagreements."""

from collections import Counter
from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_deed_limit import TRAIN
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_identity import histories
from .city_resale_signedlad import bucket

ARMS = "SRBHMFD"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N")
CLOCK = ("origin", "reference_month", "issued_on", "target_month", "label_ready")


def align(w, v):
    if any(w[k] != v[k] for k in CLOCK) or any(
        c[a] != v["cities"][k][a]
        for k, c in w["cities"].items()
        for a in ("observed_pct", "observed_sign")
    ):
        raise ValueError("different forecast windows or truth")


def design(main, simple, previous):
    signs = {
        k: (c["forecast_sign"]["K"], simple[k]["forecast_sign"]["K"])
        for k, c in main.items()
    }
    left, right = (Counter(pair[j] for pair in signs.values()) for j in (0, 1))
    both = Counter(signs.values())
    n = len(signs) - 1
    x = {}
    for k, (a, b) in signs.items():
        if a * b != -1:
            continue
        p, q = previous.get(k, (0, 0))
        x[k] = [
            1,
            a,
            bucket(main[k]["forecast_pct"]["K"]) / 3,
            bucket(simple[k]["forecast_pct"]["K"]) / 3,
            a * p,
            b * q,
            a * main[k]["forecast_sign"]["N"],
            b * simple[k]["forecast_sign"]["N"],
            (left[a] - 1) / n,
            (right[b] - 1) / n,
            (both[a, b] - 1) / n,
        ]
    return x, signs


def gain(c, q):
    a = c["forecast_pct"]["K"]
    y = c["observed_pct"]
    return [-c["forecast_sign"]["K"] * c["observed_sign"], abs(y - a) - abs(y - q)]


class History:
    def __init__(self):
        self.gram = np.eye(11) * 12
        self.rhs = np.zeros((11, 2))
        self.prefix = [(0, None)]

    def append(self, batch):
        n, beta = self.prefix[-1]
        if batch:
            x, y = map(np.asarray, zip(*batch, strict=True))
            self.gram += x.T @ x / len(x)
            self.rhs += x.T @ y / len(x)
            n += 1
            if n >= 36:
                beta = np.linalg.solve(self.gram, self.rhs)
        self.prefix.append((n, beta))

    def predict(self, x):
        def at(i):
            n, beta = self.prefix[i]
            return [n, None if beta is None else (x @ beta).tolist()]

        return at(-1), at(max(0, len(self.prefix) - 13))


def choose(c, q=None, estimate=None):
    f = c["forecast_pct"]
    calls = dict.fromkeys(ARMS, f["K"])
    if estimate is not None:
        (_, now), (_, old) = estimate
        calls.update(F=q, D=-q)
        if now is not None:
            flags = {"R": min(now) > 1e-10}
            if old is not None:
                flags.update(
                    B=flags["R"],
                    H=now[0] > 1e-10,
                    M=now[1] > 1e-10,
                    S=flags["R"] and min(old) > 1e-10,
                )
            calls.update({a: q for a, yes in flags.items() if yes})
    return {**project(c, {**f, **calls}), "est": estimate}


def replay(rows, other, ids):
    fits = {g: History() for g in sorted(set(ids.values()))}
    prev = {}
    features = []
    seq = []
    cursor = 0
    for w, v, stop in zip(rows, other, histories(rows), strict=True):
        align(w, v)
        if w["cities"].keys() != ids.keys() or v["cities"].keys() != ids.keys():
            raise ValueError("unmatched model groups")
        if (
            seq
            and str(add_months(date.fromisoformat(seq[-1]["origin"]), 1)) != w["origin"]
        ):
            raise ValueError("nonmonthly calendar")
        while cursor < stop:
            donors = []
            for k, x in features[cursor].items():
                if ids[k] in TRAIN:
                    q = other[cursor]["cities"][k]["forecast_pct"]["K"]
                    donors.append((ids[k], x, gain(rows[cursor]["cities"][k], q)))
            for g, fit in fits.items():
                fit.append([(x, y) for group, x, y in donors if group != g])
            cursor += 1
        x, prev = design(w["cities"], v["cities"], prev)
        features.append(x)
        cells = {}
        for k, c in w["cities"].items():
            q = v["cities"][k]["forecast_pct"]["K"]
            est = fits[ids[k]].predict(x[k]) if k in x else None
            cells[k] = choose(c, q, est)
        seq.append({**w, "cities": cells})
    return seq


def subset(rows, index):
    seq = []
    first = min(index, default=None)
    for w in rows:
        t = w["origin"]
        if first is None or t < first:
            cells = {k: choose(c) for k, c in w["cities"].items()}
        else:
            align(w, index[t])
            cells = {k: index[t]["cities"][k] for k in w["cities"]}
            if any(
                cells[k]["forecast_pct"][a] != c["forecast_pct"][a]
                for k, c in w["cities"].items()
                for a in "KN"
            ):
                raise ValueError("different subset calls")
        seq.append({**w, "cities": cells})
    return seq


def stress(rows, a, b):
    years, cities = Counter(), Counter()
    later = {}
    spaced = 0
    phases = [0] * 6
    for w in rows:
        d = date.fromisoformat(w["origin"])
        years[d.year] += 0
        for k, c in w["cities"].items():
            signs = c["forecast_sign"]
            if signs[a] == signs[b]:
                continue
            delta = int(hit(c, a)) - int(hit(c, b))
            years[d.year] += delta
            cities[k] += delta
            phases[(d.month - 1) % 6] += delta
            if k not in later or d >= later[k]:
                spaced += delta
                later[k] = add_months(d, 6)
    net = sum(phases)
    return {
        "net": net,
        "years": years,
        "phases": phases,
        "spaced": spaced,
        "outside": net - years[2014] - years[2021],
        "drop_two": net - sum(sorted(years.values(), reverse=True)[:2]),
        "drop_city": net - max(cities[k] for k in rows[0]["cities"]),
    }


def audit(rows):
    tape = []
    losses = []
    for w in rows:
        for k, c in w["cities"].items():
            if c["est"] is None:
                continue
            current, old = c["est"]
            q = c["forecast_pct"]["F"]
            y = gain(c, q)
            flags = c["forecast_sign"]
            picks = "".join(a for a in ARMS if flags[a] != flags["K"])
            tape.append([w["origin"], k, current, old, picks, y])
            if current[1] is not None:
                losses.append([*np.square(np.subtract(current[1], y)), *np.square(y)])
    return {
        "ledger": tape,
        "conflicts": len(tape),
        "scored": len(losses),
        "both": sum(t[3][1] is not None for t in tape),
        "mse_and_zero": np.mean(losses, axis=0).tolist() if losses else None,
        "S-K": stress(rows, "S", "K"),
        "K-N": stress(rows, "K", "N"),
    }


def evaluate(rows, parent, key):
    gates = {}
    out = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][a] != parent[tag]["scores"][a] for a in "KN"):
            raise ValueError("different frozen forecasts")
        stats = z["audit"] = audit(seq)
        for a in ("S-K", "K-N"):
            if stats[a]["net"] != z["pairs"][a]["net"]:
                raise ValueError("mismatched monthly totals")
        out[tag] = z
        if key.startswith("market"):
            if stats["ledger"] or any(z["scores"][a] != z["scores"]["K"] for a in ARMS):
                raise ValueError("unexpected control changes")
        else:
            gates[tag] = all(
                z["pairs"][a]["net"] > 0 and z["pairs"][a]["mae_delta_pp"] <= 0
                for a in ("S-K", "S-N")
            )
    if not gates:
        return {**out, "gates": {"unchanged_control": True}}
    s = out["all"]["audit"]["S-K"]
    gates["stress"] = (
        min(s["outside"], s["drop_two"], s["drop_city"], s["spaced"], *s["phases"]) > 0
    )
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
