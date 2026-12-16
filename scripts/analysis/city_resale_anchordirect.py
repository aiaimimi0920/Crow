"""Check whether direct anchored decisions survive alternate cities or year deletion."""

from collections import Counter

import numpy as np

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_twinquarter import growth

ARMS = "BDMLRTH"
PAIRS = tuple(k + "-N" for k in ARMS) + tuple("B-" + k for k in ARMS[1:])


def features(local, signs, ids):
    base = (local.T - 1000) / 10
    mean = base[ids].mean(axis=0)
    return np.column_stack((base, np.broadcast_to(mean, base.shape), signs))


def estimates(history, test, deletion):
    gram, rhs = zip(*history, strict=True)
    total = np.sum(gram, axis=0) + 6 * np.eye(7)
    values = np.sum(rhs, axis=0)
    pred = test @ np.linalg.solve(total, values)
    if not deletion or len(history) < 48:
        return pred, None

    def removed(seq):
        sums = np.cumsum(np.stack([np.zeros_like(seq[0]), *seq]), axis=0)
        return sums[12:] - sums[:-12]

    weights = np.linalg.solve(
        total - removed(gram), (values - removed(rhs))[..., None]
    )[..., 0]
    trials = test @ weights.T
    return pred, np.column_stack((trials.min(axis=1), trials.max(axis=1)))


def predict(ticks, public, windows, signs, lag, reference):
    folds = {"D": np.arange(20), "L": np.arange(0, 20, 2), "R": np.arange(1, 20, 2)}
    history = {k: [] for k in folds}
    saved = []
    archive = {}
    for i, w in enumerate(windows):
        t = w["origin"]
        m = i + 4 - lag
        day = w["issued_on"]
        if not public[m] <= day < public[m + 1]:
            raise ValueError("unmatched publication")
        while (end := len(history["D"]) + 10) < m and public[end] < day:
            j = len(history["D"])
            for k, ids in folds.items():
                x = saved[j][k]
                y = np.array(
                    [direction(growth(r)) for r in ticks[end - 5 : end + 1, ids].T]
                )
                history[k].append((x.T @ x / len(ids), x.T @ y / len(ids)))
        x = {
            k: features(ticks[m - 2 : m + 1], signs[i], ids) for k, ids in folds.items()
        }
        saved.append({k: x[k][ids] for k, ids in folds.items()})
        n = len(history["D"])
        if n < 36:
            continue
        scores = {}
        for k in folds:
            pred, limits = estimates(history[k], x[k][20:], k == "D")
            scores[k] = pred.tolist()
            if k == "D":
                scores["bounds"] = None if limits is None else limits.tolist()
        old = reference[t]
        if n != old["full_n"] or not np.allclose(
            scores["D"], np.array(old["values"]["B"])[:, 2], rtol=0, atol=1e-10
        ):
            raise ValueError("unmatched direct fit")
        archive[t] = {"n": n, "scores": scores}
    if archive.keys() != reference.keys():
        raise ValueError("inconsistent decision dates")
    return archive


def decide(n, record, j):
    f = dict.fromkeys("N" + ARMS, n)
    if not record or not direction(n):
        return f
    scores = record["scores"]
    sign = -direction(n)
    votes = {k: direction(scores[k][j]) == sign for k in "DLR"}
    limits = scores["bounds"]
    stable = (
        votes["D"]
        and limits is not None
        and all(direction(v) == sign for v in limits[j])
    )
    together = all(votes.values())
    for k, active in {
        **votes,
        "M": sum(votes.values()) >= 2,
        "B": together,
        "T": stable,
        "H": together and stable,
    }.items():
        if active:
            f[k] = -n / 2
    return f


def evaluate(windows, archive, cities, reference):
    index = {k: i for i, k in enumerate(cities)}
    rows = []
    events = []
    last = {}
    spaced = Counter(n=0, net=0)
    split = Counter(n=0, net=0)
    for i, w in enumerate(windows):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            j = index[k]
            n = c["forecast_pct"]["N"]
            f = decide(n, archive.get(t), j)
            cell = cells[k] = project(c, f)
            flips = [a for a in ARMS if f[a] != n]
            if not flips:
                continue
            data = archive[t]["scores"]
            gain = int(c["observed_sign"] == -direction(n)) - int(hit(cell, "N"))
            events.append(
                {
                    "origin": t,
                    "issued": w["issued_on"],
                    "month": w["reference_month"],
                    "city": k,
                    "gain": gain,
                    "flips": flips,
                    "N": n,
                    "y": c["observed_pct"],
                    "scores": [data[a][j] for a in "DLR"],
                    "bounds": data["bounds"][j] if data["bounds"] else None,
                }
            )
            if "D" in flips and direction(data["L"][j]) * direction(data["R"][j]) < 0:
                split.update(n=1, net=gain)
            if "B" in flips and i - last.get(k, -6) >= 6:
                last[k] = i
                spaced.update(n=1, net=gain)
        rows.append({"origin": t, "cities": cells})
    out = {"events": events, "spaced": spaced, "D_when_halves_opposed": split}
    checks = {"spaced": spaced["net"] > 0}
    for key, seq in (("all", rows), ("recent", rows[-70:])):
        g = out[key] = summarize(seq, PAIRS)
        if any(g["scores"][arm] != reference[key]["scores"][arm] for arm in "ND"):
            raise ValueError("different direct scores")
        diff = g["pairs"]["B-N"]
        checks[key] = (
            diff["net"] > 0
            and diff["mae_delta_pp"] <= 0
            and g["scores"]["N"]["coverage"] == g["scores"]["B"]["coverage"]
        )
    g = out["all"]
    checks["year"] = min(v["B-N"] for v in g["omit_year"].values()) > 0
    checks["controls"] = all(g["pairs"]["B-" + k]["net"] > 0 for k in ARMS[1:])
    checks["intervals"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {**out, "checks": checks}


def unique(events):
    result = {}
    for arm in ARMS:
        first = {}
        for e in sorted(events, key=lambda e: e["issued"]):
            if arm in e["flips"]:
                first.setdefault((e["city"], e["month"]), e["gain"])
        result[arm] = {"n": len(first), "net": sum(first.values())}
    return result
