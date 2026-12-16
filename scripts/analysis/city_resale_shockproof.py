"""Cross-group selection after removing any two shared target-month shocks."""

from datetime import date

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import error, hit
from .city_fold_harness import project
from .city_resale_identity import histories
from .city_resale_modelclash import align

ARMS = "PSRHMA"
PAIRS = tuple(a + "-L" for a in ARMS) + (
    "P-N",
    "P-B",
    "P-J",
    "P-K",
    "L-N",
    "J-N",
    "L-J",
)
STRESS = ("P-N", "L-N", "J-N", "L-J", "P-L")


def floor_after_shocks(monthly):
    """Independent worst remaining sum per column. Axis 0 is monthly origin."""
    if not len(monthly):
        return np.zeros(monthly.shape[1:])
    # A target price month hits six consecutive origins, truncated at either edge.
    pad = np.zeros((5, *monthly.shape[1:]))
    prefix = np.concatenate((pad[:1], pad, monthly, pad)).cumsum(axis=0)
    six = prefix[6:] - prefix[:-6]
    best = np.maximum(0, six.max(axis=0))
    # Two overlapping windows delete their union, never their intersection twice.
    for length in range(7, min(12, len(prefix))):
        best = np.maximum(best, (prefix[length:] - prefix[:-length]).max(axis=0))
    if len(six) > 6:
        disjoint = np.maximum.accumulate(six[:-6], axis=0) + six[6:]
        best = np.maximum(best, disjoint.max(axis=0))
    return prefix[-1] - best


def gain(c, a, b):
    return int(hit(c, a)) - int(hit(c, b)), error(c, b) - error(c, a)


def sensitivity(rows, pair):
    a, b = pair.split("-")
    keys = sorted(rows[0]["cities"])
    raw = np.array([[gain(w["cities"][k], a, b) for k in keys] for w in rows])
    total = raw.sum(axis=1, keepdims=True)
    floor = floor_after_shocks(np.concatenate((total, total - raw), axis=1))
    worst = floor[1:].argmin(axis=0)
    return {
        "two_months": floor[0].tolist(),
        "also_one_city": floor[1:].min(axis=0).tolist(),
        "omitted": [keys[i] for i in worst],
    }


def evidence(rows, ids, allowed):
    """Yield one donor tape per issue, admitting labels only as they mature."""
    groups = sorted(set(ids.values()))
    donors = sorted(allowed)
    if not allowed or not allowed <= set(groups):
        raise ValueError("missing donor groups")
    # Each row has pooled, down and up evidence for each recipient cohort.
    values = np.zeros((len(rows), len(groups), 3, 2))
    cursor = 0
    for i, stop in enumerate(histories(rows)):
        if rows[i]["cities"].keys() != ids.keys() or (
            i
            and str(add_months(date.fromisoformat(rows[i - 1]["origin"]), 1))
            != rows[i]["origin"]
        ):
            raise ValueError("unbalanced or nonmonthly panel")
        while cursor < stop:
            by_group = {g: np.zeros((3, 2)) for g in donors}
            for k, c in rows[cursor]["cities"].items():
                g = ids[k]
                s = c["forecast_sign"]
                if g in by_group and s["L"] * s["N"] == -1:
                    delta = gain(c, "L", "N")
                    by_group[g][0] += delta
                    by_group[g][1 if s["L"] < 0 else 2] += delta
            for j, target in enumerate(groups):
                for g in donors:
                    if g != target:
                        values[cursor, j] += by_group[g]
            cursor += 1
        raw = values[:stop].sum(axis=0)
        safe = floor_after_shocks(values[:stop])
        yield stop, {g: (raw[j, 0], *safe[j]) for j, g in enumerate(groups)}


def positive(pair):
    return pair[0] > 0 and pair[1] > 1e-10


def select(sign, proof):
    raw, pooled, down, up = proof
    flags = (
        positive(pooled),
        positive(up if sign > 0 else down),
        positive(raw),
        pooled[0] > 0,
        pooled[1] > 1e-10,
        False,
    )
    return "".join(a for a, v in zip(ARMS, flags, strict=True) if v)


def replay(rows, ids, allowed):
    seq = []
    for w, (stop, stats) in zip(rows, evidence(rows, ids, allowed), strict=True):
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            s = c["forecast_sign"]
            calls = {a: f[a] for a in "LBNJK"}
            calls.update(dict.fromkeys(ARMS, f["L"]))
            record = None
            if s["L"] != s["N"]:
                if s["L"] * s["N"] != -1:
                    raise ValueError("changed direction coverage")
                proof = stats[ids[k]]
                flags = select(s["L"], proof)
                calls.update({a: f["N"] for a in ARMS if a not in flags})
                record = {
                    "origin": w["origin"],
                    "city": k,
                    "group": ids[k],
                    "latest_origin": rows[stop - 1]["origin"] if stop else None,
                    "evidence": [v.tolist() for v in proof],
                    "use_L": flags,
                    "L": f["L"],
                    "N": f["N"],
                }
            cells[k] = {**project(c, calls), "choice": record}
        seq.append({**w, "cities": cells})
    return seq


def subset(rows, index):
    result = []
    for w in rows:
        t = w["origin"]
        if t < min(index):
            cells = {}
            for k, c in w["cities"].items():
                f = c["forecast_pct"]
                if f["L"] != f["N"]:
                    raise ValueError("different pre-panel calls")
                cells[k] = {
                    **project(c, {**f, **dict.fromkeys(ARMS, f["L"])}),
                    "choice": None,
                }
        else:
            align(w, index[t])
            cells = {k: index[t]["cities"][k] for k in w["cities"]}
            if any(
                cells[k]["forecast_pct"][a] != c["forecast_pct"][a]
                for k, c in w["cities"].items()
                for a in "LBNJK"
            ):
                raise ValueError("different subset baselines")
        result.append({**w, "cities": cells})
    return result
