"""Transfer cross-sectional residual ranks, not the training market's trend."""

from collections import Counter
from datetime import date

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_identity import histories
from .city_resale_peakspread import spread

ARMS = "SDYFAM"
PAIRS = tuple(k + "-K" for k in ARMS) + ("S-N", "K-N", "S-F", "S-Y")
FEATURES = {"S": slice(None), "D": slice(2), "Y": slice(2, 3)}


def ranks(values):
    a = np.asarray(values, dtype=np.int64)
    if len(a) < 2:
        raise ValueError("need peers for ranking")
    return np.sign(a[:, None] - a[None, :]).sum(axis=1) / (len(a) - 1)


def design(w, keys, books):
    cal, new = books
    m = date.fromisoformat(w["reference_month"] + "-01")
    prev = add_months(m, -3)
    data = []
    for k in keys:
        d = spread(cal, new, m, k, w["issued_on"])
        p = spread(cal, new, prev, k, w["issued_on"])
        data.append((d, d - p, cal[m]["ticks"][k][1]))
    return ranks(data)


def transfer(donors, keys, books):
    gram = 12 * np.eye(3)
    rhs = np.zeros(3)
    cursor = 0
    count = 0
    first = str(add_months(min(books[0]), 3))[:7]
    for w, stop in zip(donors, histories(donors), strict=True):
        while cursor < stop:
            row = donors[cursor]
            cursor += 1
            if row["reference_month"] < first:
                continue
            x = design(row, keys, books)
            err = np.array(
                [
                    c["observed_pct"] - c["forecast_pct"]["K"]
                    for c in (row["cities"][k] for k in keys)
                ]
            )
            gram += x.T @ x / len(keys)
            rhs += x.T @ (err - err.mean()) / len(keys)
            count += 1
        yield (
            w,
            count,
            {
                a: np.linalg.solve(gram[s, s], rhs[s])
                if count >= 36
                else np.zeros_like(rhs[s])
                for a, s in FEATURES.items()
            },
        )


def reorder(base, delta, same_side=False):
    result = base.copy()
    for side in (-1, 1) if same_side else (None,):
        ids = [
            i
            for i, v in enumerate(base)
            if direction(v) and (side is None or direction(v) == side)
        ]
        order = sorted(ids, key=lambda i: (base[i] + delta[i], base[i]))
        for i, v in zip(order, sorted(base[i] for i in ids), strict=True):
            result[i] = v
    return result


def replay(rows, books, donors, donor_keys, other):
    keys = sorted(rows[0]["cities"])
    positions = {k: i for i, k in enumerate(keys)}
    if set(keys) & set(donor_keys) or set(HOLDOUT_CITIES) & (
        set(keys) | set(donor_keys)
    ):
        raise ValueError("overlapping or reserved cities")
    seq = []
    fits = transfer(donors, sorted(donor_keys), other)
    for w, (ref, n, beta) in zip(rows, fits, strict=True):
        if any(w[k] != ref[k] for k in ("origin", "reference_month", "issued_on")):
            raise ValueError("unmatched transfer clock")
        x = design(w, keys, books) if n >= 36 else np.zeros((len(keys), 3))
        base = [w["cities"][k]["forecast_pct"]["K"] for k in keys]
        delta = {a: (x[:, s] @ beta[a]).tolist() for a, s in FEATURES.items()}
        full = delta["S"]
        delta["F"] = full[-1:] + full[:-1]
        values = {a: reorder(base, v) for a, v in delta.items()}
        values["M"] = reorder(base, full, same_side=True)
        values["A"] = [
            v + d if direction(v) and direction(v + d) else v
            for v, d in zip(base, full, strict=True)
        ]
        if any(sorted(v) != sorted(base) for k, v in values.items() if k != "A"):
            raise ValueError("monthly budget changed")
        cells = {}
        for k, c in w["cities"].items():
            i = positions[k]
            f = c["forecast_pct"]
            arms = {a: v[i] for a, v in values.items()}
            cells[k] = {**project(c, {**f, **arms}), "peak": f["S"] != f["K"]}
        seq.append({**w, "cities": cells, "mature": n, "beta": beta["S"].tolist()})
    return seq


def subset(rows, index):
    seq = []
    for w in rows:
        t = w["origin"]
        if t < min(index):
            cells = {}
            for k, c in w["cities"].items():
                f = c["forecast_pct"]
                cells[k] = {
                    **project(c, {**f, **dict.fromkeys(ARMS, f["K"])}),
                    "peak": f["S"] != f["K"],
                }
            seq.append({**w, "cities": cells, "mature": 0, "beta": None})
            continue
        source = index[t]
        cs = {k: source["cities"][k] for k in w["cities"]}
        if source["issued_on"] != w["issued_on"] or any(
            c["observed_pct"] != w["cities"][k]["observed_pct"]
            or c["forecast_pct"]["K"] != w["cities"][k]["forecast_pct"]["K"]
            for k, c in cs.items()
        ):
            raise ValueError("inconsistent subset")
        seq.append({**source, "cities": cs})
    return seq


def audit(rows):
    changes = []
    monthly = []
    cities = Counter()
    phases = [0] * 6
    peak = Counter()
    for w in rows:
        t = w["origin"]
        net = 0
        for k, c in w["cities"].items():
            s, f = c["forecast_sign"], c["forecast_pct"]
            if c["peak"]:
                peak["n"] += 1
            if s["K"] == s["S"]:
                continue
            y = c["observed_sign"]
            diff = y * s["S"]
            net += diff
            cities[k] += diff
            if c["peak"]:
                peak["changed"] += 1
                peak["net"] += diff
            changes.append([t, k, f["K"], f["S"], y, c["observed_pct"], c["peak"]])
        monthly.append(net)
        phases[(int(t[5:7]) - 1) % 6] += net
    return {
        "ledger": changes,
        "monthly": monthly,
        "fits": [[w["origin"], w["mature"], w["beta"]] for w in rows],
        "peak": peak,
        "phases": phases,
        "omit_two": sum(monthly) - cities["北京"] - cities["成都"],
        "drop_city": sum(monthly) - max([0, *cities.values()]),
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[i : i + 6]) for i in range(len(rows) - 5)]),
    }


def evaluate(seq, prior):
    gates = {}
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "KN":
            if z["scores"][k] != prior[tag]["scores"][k]:
                raise ValueError("different control scores")
        a = z["audit"] = audit(batch)
        p = z["pairs"]
        if (
            sum(a["phases"]) != p["S-K"]["net"]
            or a["peak"]["n"] != len(prior[tag]["audit"]["ledger"])
            or p["M-K"]["gained"]
            or p["M-K"]["lost"]
        ):
            raise ValueError("inconsistent action counts")
        gates[tag] = all(
            p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-K")
        )
        out[tag] = z
    a = out["all"]["audit"]
    gates["stress"] = min(a["omit_two"], a["drop6"], a["drop_city"], *a["phases"]) > 0
    gates["controls"] = min(out["all"]["pairs"][k]["net"] for k in ("S-Y", "S-F")) > 0
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    return {**out, "gates": gates}
