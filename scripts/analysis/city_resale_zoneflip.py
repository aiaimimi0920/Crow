"""Cross-cohort re-estimation restricted to consecutive sign reversals."""

from statistics import mean

import numpy as np

from . import city_resale_zonepace as pace
from .city_fold_harness import project
from .city_paired_study import month_counts, summarize
from .city_resale_identity import histories

CONTROLS = pace.CONTROLS + "I"
PAIRS = (*pace.PAIRS, "S-I", "I-X", "T-B")


def vector(v):
    if not v or not v[3]:
        return None
    return [*v[:3], 0, *v[4:]]


def estimates(pool, v, prior):
    est = pool.predict(vector(v))
    if est is not None:
        if prior is None:
            raise ValueError("missing full pool comparison")
        est["T"] = prior["S"]
        est["I"] = (pool.xy[0] / pool.n).tolist()
    return est


def attach(c, pool):
    v = c.get("vector")
    est = estimates(pool, v, c.get("est"))
    f = c["forecast_pct"]
    x = f["X"]
    calls = dict.fromkeys("S" + CONTROLS, x)
    if est:
        for key, (p, d) in est.items():
            if p < 0.5 and d > 1e-10:
                calls[key] = -x / 2
        if est["S"][0] < 0.5:
            calls["H"] = -x / 2
    return {
        **project(c, {**f, **calls}),
        "vector": vector(v),
        "est": est,
        "months": pool.n,
    }


def replay(rows, book, groups, allowed, reports):
    base = pace.replay(rows, book, groups, allowed, reports)
    pools = {g: pace.Pool() for g in set(groups.values())}
    cursor = 0
    out = []
    for row, end in zip(base, histories(base), strict=True):
        while cursor < end:
            pace.train(out[cursor], groups, allowed, pools)
            cursor += 1
        cs = {k: attach(c, pools[groups[k]]) for k, c in row["cities"].items()}
        out.append({**row, "cities": cs})
    return out


def subset(rows, index):
    out = pace.subset(rows, index)
    for w in out:
        if w["origin"] < min(index):
            w["cities"] = {k: attach(c, pace.Pool()) for k, c in w["cities"].items()}
    return out


def audit(rows):
    # The indicator is a constant on this stratum; restore it for the parent's reporting only.
    report = [
        {
            **w,
            "cities": {
                k: {**c, "vector": [*c["vector"][:3], 1, *c["vector"][4:]]}
                if c["vector"]
                else c
                for k, c in w["cities"].items()
            },
        }
        for w in rows
    ]
    z = pace.audit(report)
    monthly = []
    samples = []
    for w in rows:
        group = []
        for c in w["cities"].values():
            if c["est"] is None:
                continue
            correct = int(c["forecast_sign"]["X"] == c["observed_sign"])
            err = {k: (v[0] - correct) ** 2 for k, v in c["est"].items()}
            samples.append((correct, c["est"], err))
            group.append(err)
        monthly.append([len(group), *(sum(d[j] for d in group) for j in "STI")])
    if not samples:
        return z
    z["actual"] = mean(h for h, _, _ in samples)
    z["predicted"] = {k: mean(a[k][0] for _, a, _ in samples) for k in samples[0][1]}
    for j, key in enumerate("TI", 2):
        loss = mean(err[key] for _, _, err in samples)
        for label in ("all", "flip"):
            z["brier"][label]["loss"][key] = loss
        z["monthly"][key] = mean(d[j] / d[0] for d in monthly if d[0])
    for length, ci in z["intervals"].items():
        draws = month_counts(tuple(w["origin"] for w in rows), length) @ np.asarray(
            monthly
        )
        d = draws[draws[:, 0] > 0]
        if len(d) != ci["valid"]:
            raise ValueError("unmatched month draws")
        for j, key in enumerate("TI", 2):
            ci["bounds"][key] = np.quantile(
                (d[:, 1] - d[:, j]) / d[:, 0], [0.025, 0.975]
            ).tolist()
    return z


def evaluate(rows, prior):
    out = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][j] != prior[tag]["scores"][j] for j in "NAX"):
            raise ValueError("unmatched parent scores")
        out[tag] = {**z, "audit": audit(seq)}
    return out


def accepted(results):
    for tag in ("all", "recent"):
        for key in ("S-X", "S-N"):
            p = results[tag]["pairs"][key]
            if p["net"] <= 0 or p["mae_delta_pp"] > 1e-10:
                return False
        all_rows = results[tag]["audit"]["brier"].get("all")
        if not all_rows or any(
            all_rows["loss"]["S"] >= all_rows["loss"][k] for k in "BCLRVIT"
        ):
            return False
    full = results["all"]
    return (
        min(full["pairs"]["S-" + k]["net"] for k in CONTROLS) > 0
        and min(full["audit"]["stress"].values()) > 0
        and results["unique"]["net"] > 0
        and all(
            ci["bounds"] and max(ci["bounds"][k][1] for k in "LT") < 0
            for ci in full["audit"]["intervals"].values()
        )
        and min(v["S-X"]["hit_delta_pp"][0] for v in full["intervals"].values()) > 0
    )
