"""Separated analogues for persistent forecasts, using matured out-of-group labels."""

from collections import Counter
from datetime import date
from fractions import Fraction
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_identity import histories
from .city_resale_lowecho import months
from .city_resale_modelclash import align

ARMS = "PDRCFM"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-N",)


def fingerprint(prices):
    # Six times each mean of doubled ticks, with the neutral value subtracted.
    a, b, c, d, e, f = prices
    return (6 * f, 3 * (d + e), 2 * (a + b + c))


def paths(rows, cal):
    output = []
    run = Counter()
    for i, w in enumerate(rows):
        if (
            i
            and str(add_months(date.fromisoformat(rows[i - 1]["origin"]), 1))
            != w["origin"]
        ):
            raise ValueError("nonmonthly spell")
        m = date.fromisoformat(w["reference_month"] + "-01")
        data = [r for r, _ in months(cal, m, w["issued_on"])[-6:]]
        center = (
            fingerprint(
                [int(2 * median(v[0] - 1000 for v in r.values())) for r in data]
            )
            if len(data) == 6
            else None
        )
        frame = {}
        for k, c in w["cities"].items():
            a = c["forecast_sign"]["L"]
            run[k] = run[k] + a if a * run[k] > 0 else a
            if abs(run[k]) >= 7 and center is not None:
                local = fingerprint([2 * (r[k][0] - 1000) for r in data])
                frame[k] = (a, local + center)
        output.append(frame)
    return output


def shortlist(distances, origins, gap):
    chosen = []
    for i in sorted(distances, key=lambda j: (distances[j], -j)):
        if all(abs(i - j) >= gap for j in chosen):
            chosen.append(i)
            if len(chosen) == 5:
                break
    if len(chosen) < 5:
        return None
    net = Fraction()
    error = 0.0
    for j in chosen:
        votes = origins[j]
        net += Fraction(sum(x for x, _ in votes), len(votes))
        error += sum(e for _, e in votes) / len(votes)
    return chosen, net, error


def match(vec, donors):
    if donors is None:
        return None
    dates, features, labels = donors
    diff = np.abs(features - vec)
    city = diff[:, :3].sum(1)
    market = diff[:, 3:].sum(1)
    trials = {}
    for arm, distance in (("P", city + market), ("F", city), ("M", market)):
        best = np.full(dates[-1] + 1, np.iinfo(np.int64).max, dtype=np.int64)
        np.minimum.at(best, dates, distance)
        votes = {}
        for i in np.flatnonzero(distance == best[dates]):
            votes.setdefault(int(dates[i]), []).append(labels[i])
        lookup = {j: int(best[j]) for j in votes}
        trials[arm] = shortlist(lookup, votes, 6)
        if arm == "P":
            trials["C"] = shortlist(lookup, votes, 1)
    return trials


def decide(trials):
    flags = ""
    if not trials:
        return flags
    for arm, z in trials.items():
        if not z:
            continue
        _, net, error = z
        if net >= 3 and error <= 0:
            flags += arm
        if arm == "P":
            if net >= 3:
                flags += "D"
            if net > 0 and error <= 0:
                flags += "R"
    return flags


def training(rows, features, ids, train, stop):
    samples = {a: [] for a in (-1, 1)}
    for i in range(stop):
        for k, (a, x) in features[i].items():
            if ids[k] not in train:
                continue
            c = rows[i]["cities"][k]
            f, y = c["forecast_pct"]["L"], c["observed_pct"]
            samples[a].append(
                (i, ids[k], x, (-a * c["observed_sign"], abs(y + f / 2) - abs(y - f)))
            )
    sets = {}
    for g in set(ids.values()):
        for a, group in samples.items():
            data = [(i, x, l) for i, h, x, l in group if g != h]
            if len(data) < 5:
                continue
            indices, vecs, labels = zip(*data, strict=True)
            sets[g, a] = (np.array(indices), np.array(vecs), labels)
    return sets


def apply(c, flags):
    f = c["forecast_pct"]
    return project(
        c,
        {
            **{a: f[a] for a in "LBNJK"},
            **{a: (-f["L"] / 2 if a in flags else f["L"]) for a in ARMS},
        },
    )


def replay(rows, cal, ids, train):
    features = paths(rows, cal)
    result = []
    for i, (w, stop) in enumerate(zip(rows, histories(rows), strict=True)):
        if ids.keys() != w["cities"].keys():
            raise ValueError("unmatched panel")
        sets = training(rows, features, ids, train, stop)
        cells = {}
        for k, c in w["cities"].items():
            flags = ""
            info = None
            if k in features[i]:
                a, x = features[i][k]
                trials = match(x, sets.get((ids[k], a)))
                flags = decide(trials)
                p = trials["P"] if trials else None
                info = {
                    "flags": flags,
                    "matched": bool(p),
                    "wrong": a * c["observed_sign"] < 0,
                }
                if flags and p:
                    info.update(
                        months=[rows[j]["origin"] for j in p[0]],
                        net=str(p[1]),
                        error=p[2],
                    )
            cells[k] = {**apply(c, flags), "spell": info}
        result.append({**w, "cities": cells})
    return result


def subset(rows, index):
    out = []
    for w in rows:
        t = w["origin"]
        if t < min(index):
            cells = {k: {**apply(c, ""), "spell": None} for k, c in w["cities"].items()}
        else:
            align(w, index[t])
            cells = {k: index[t]["cities"][k] for k in w["cities"]}
            if any(
                v["forecast_pct"]["L"] != w["cities"][k]["forecast_pct"]["L"]
                for k, v in cells.items()
            ):
                raise ValueError("different forecasts")
        out.append({**w, "cities": cells})
    return out
