"""Learn the incremental value of restoring the earlier call, only from disagreements."""

from collections import Counter, defaultdict

import numpy as np

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_bandchoice import choose, conflict, spaced
from .city_resale_identity import histories
from .city_reversal_metrics import paired

CONTROLS = "DMKSTG"
PAIRS = tuple("P-" + k for k in "AN" + CONTROLS) + tuple(k + "-A" for k in CONTROLS)
FEATURES = {"P": range(7), "D": range(5), "M": (0, 1, 2, 5, 6), "K": range(3)}


def design(calls):
    if len(calls) < 2:
        raise ValueError("missing market")
    totals = [sum(direction(pair[i].value) for pair in calls.values()) for i in (0, 1)]
    out = {}
    for k, (x, y) in calls.items():
        if not conflict(x, y) or x.flags is None or y.flags is None:
            continue
        a, b = abs(x.value), abs(y.value)
        side = direction(x.value)
        out[k] = [
            1,
            side,
            (a - b) / (a + b),
            (side * totals[0] - 1) / (len(calls) - 1),
            (-side * totals[1] - 1) / (len(calls) - 1),
            int(x.flags["G"]),
            int(y.flags["G"]),
        ]
    return out


class Fit:
    def __init__(self):
        self.n = 0
        self.xx = np.diag([0.0] + [12.0] * 6)
        self.xy = np.zeros((7, 2))

    def add(self, examples):
        if not examples:
            return
        x, y = map(np.asarray, zip(*examples, strict=True))
        self.xx += x.T @ x / len(x)
        self.xy += x.T @ y / len(x)
        self.n += 1

    def models(self):
        if self.n < 36:
            return {}
        return {
            key: np.linalg.solve(self.xx[np.ix_(ids, ids)], self.xy[list(ids)])
            for key, ids in FEATURES.items()
        }


def decide(x, y, row, models):
    out = dict.fromkeys("PDMKST", y.value)
    out["G"] = choose(x, y)["G"]
    if row is None or not models:
        return out, None
    gains = {
        k: (np.asarray(row)[list(FEATURES[k])] @ beta).tolist()
        for k, beta in models.items()
    }
    picks = {k: min(v) > 1e-10 for k, v in gains.items()}
    picks.update(S=gains["P"][0] > 1e-10, T=bool(row[5] and not row[6]))
    out.update({k: x.value for k, v in picks.items() if v})
    return out, gains


def settle(w, features, ids, allowed, history):
    examples = defaultdict(list)
    for k, x in features.items():
        if ids[k] not in allowed:
            continue
        c = w["cities"][k]
        y = c["observed_pct"]
        a, b = c["early"].value, c["call"].value
        gains = [direction(a) * direction(y), abs(b - y) - abs(a - y)]
        for g in history:
            if g != ids[k]:
                examples[g].append((x, gains))
    for g, batch in examples.items():
        history[g].add(batch)


def replay(rows, ids, allowed):
    history = {g: Fit() for g in set(ids.values())}
    cursor = 0
    inputs = []
    out = []
    for w, end in zip(rows, histories(rows), strict=True):
        if w["cities"].keys() != ids.keys():
            raise ValueError("different training groups")
        while cursor < end:
            settle(rows[cursor], inputs[cursor], ids, allowed, history)
            cursor += 1
        calls = {k: (c["early"], c["call"]) for k, c in w["cities"].items()}
        inputs.append(design(calls))
        models = {g: h.models() for g, h in history.items()}
        cs = {}
        for k, c in w["cities"].items():
            f, gains = decide(*calls[k], inputs[-1].get(k), models[ids[k]])
            cs[k] = {
                **project(c, {**c["forecast_pct"], **f}),
                "gains": gains,
                "months": history[ids[k]].n,
            }
        out.append({"origin": w["origin"], "cities": cs})
    return out


def subset(rows, index):
    out = []
    for w in rows:
        t = w["origin"]
        if t in index:
            cs = {k: index[t][k] for k in w["cities"]}
        else:
            if t >= min(index) or any(
                c["early"].flags or c["call"].flags for c in w["cities"].values()
            ):
                raise ValueError("unexpected cold start")
            cs = {
                k: {
                    **project(
                        c,
                        {
                            **c["forecast_pct"],
                            **dict.fromkeys("P" + CONTROLS, c["call"].value),
                        },
                    ),
                    "gains": None,
                    "months": 0,
                }
                for k, c in w["cities"].items()
            }
        out.append({"origin": t, "cities": cs})
    return out


def audit(rows):
    tape = []
    monthly = Counter()
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            if c["gains"] is None:
                continue
            flags = c["forecast_sign"]
            actions = "".join(a for a in "P" + CONTROLS if flags[a] != flags["A"])
            tape.append([t, k, c["months"], actions, c["gains"]])
            if "P" in actions:
                monthly[t] += flags["P"] * c["observed_sign"]
    values = [monthly[w["origin"]] for w in rows]
    net = sum(values)
    cs = [c for w in rows for c in w["cities"].values()]

    def only(a, b):
        return paired(
            [
                c
                for c in cs
                if c["forecast_sign"][a]
                != c["forecast_sign"]["A"]
                == c["forecast_sign"][b]
            ],
            a,
            "A",
        )

    return {
        "ledger": tape,
        "spaced": spaced(rows, "P"),
        "action_months": len(monthly),
        "drop12": net
        - max([0] + [sum(values[i : i + 12]) for i in range(len(values) - 11)]),
        "outside": sum(
            v for t, v in monthly.items() if t[:7] not in ("2023-03", "2023-04")
        ),
        "only_p": only("P", "D"),
        "only_d": only("D", "P"),
        "veto": only("S", "P"),
    }


def evaluate(rows):
    return {
        tag: {**summarize(seq, PAIRS), "audit": audit(seq)}
        for tag, seq in (("all", rows), ("recent", rows[-70:]))
    }
