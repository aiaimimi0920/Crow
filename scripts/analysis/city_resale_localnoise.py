"""Calibrate reversal risk with city instability observable before the voting quarter."""

from collections import Counter, defaultdict
from datetime import date
from itertools import pairwise
from math import fsum, tanh

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_peerodds as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_erroranalog import membership
from .city_resale_identity import histories
from .city_resale_pairrisk import market_at

COLUMNS = {
    "C": prior.BASE,
    "Y": (*prior.BASE, 6, 8),
    "P": (*prior.BASE, 7, 9),
    "H": (*prior.BASE, 6, 7),
    "B": tuple(range(10)),
}


def instability(cal, ref, m, issued, keys):
    if add_months(m, -38) < max(min(cal), min(ref)):
        return {}
    others = ref[m]["ticks"].keys()
    if others & set(keys):
        raise ValueError("overlapping validation panels")
    end = add_months(m, -3)

    def series(book, k):
        return [direction(v - 1000) for v in prices(book, end, k, 36, issued)]

    panel = [series(ref, k) for k in others]
    cost = [
        {s: sum(abs(v - s) for v in month) for s in (-1, 0, 1)}
        for month in zip(*panel, strict=True)
    ]
    result = {}
    for k in keys:
        seq = series(cal, k)
        switches = sum(abs(a - b) for a, b in pairwise(seq))
        distance = sum(row[v] for row, v in zip(cost, seq, strict=True))
        result[k] = (switches / 35, distance / (36 * len(panel)))
    return result


def features(c, market, noise):
    a = c["forecast_pct"]["A"]
    s = direction(a)
    u = tanh(s * (c["ticks"][0] - 1000) / 5)
    v = s * market[1]
    j, e = noise
    return (1, s, tanh(abs(a)), u, s * market[0], v, j, e, j * u, e * v)


class Fit(prior.Fit):
    def __init__(self):
        self.n = 0
        self.xx = np.eye(10) * 6
        self.xx[0, 0] = 0
        self.xy = np.zeros(10)

    def model(self):
        if self.n < 36:
            return None
        return {
            arm: np.linalg.solve(self.xx[np.ix_(ids, ids)], self.xy[list(ids)])
            for arm, ids in COLUMNS.items()
        }


def decide(c, model, x):
    old = c["forecast_pct"]
    a = old["A"]
    out = dict.fromkeys(prior.Study.ARMS, a)
    out.update(N=old["N"], D=old["D"], R=old["B"])
    if model is None or x is None:
        return out, None
    scores = {
        arm: min(1.0, max(0.0, float([x[i] for i in COLUMNS[arm]] @ beta)))
        for arm, beta in model.items()
    }
    change = {arm: p > 0.5 for arm, p in scores.items()}
    change["L"] = change["B"] and not change["C"]
    change["T"] = change["B"] and a * (c["ticks"][1] - 1000) < 0
    out.update({arm: -a / 2 for arm, on in change.items() if on})
    return out, scores


def audit(rows):
    out = flow.audit(rows)
    records = []
    cities = Counter()
    years = defaultdict(list)
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            p = c.get("odds")
            if not p:
                continue
            s = c["forecast_sign"]["A"]
            y = int(s * c["observed_sign"] < 0)
            side = s * direction(c["ticks"][0] - 1000)
            row = [t, k, c["year_end"], c["issued"], y, p, side, c["trained"]]
            records.append(row)
            cities[k] += (p["C"] - y) ** 2 - (p["B"] - y) ** 2
            years[t[:4]].append(row)
    out["odds"] = {
        "records": records,
        "all": prior.summarize(records),
        **{
            name: prior.summarize([r for r in records if r[6] == s])
            for name, s in (("different", -1), ("flat", 0), ("support", 1))
        },
        "drop_city": fsum(cities.values()) - max([0, *cities.values()]),
        "by_year": {k: prior.summarize(v) for k, v in years.items()},
    }
    return out


class Study(prior.Study):
    audit = staticmethod(audit)

    def replay(self, windows, clock, book, ids, train):
        rows = super().replay(windows, clock, book, ids, train)
        cal = book[1][0][0][0]
        ref = self.refs[id(cal)]
        pools = membership(ids, train)
        fits = {g: Fit() for g in pools}
        schedule = [clock[w["origin"]] for w in rows]
        batches = []
        cursor = 0
        for w, info, end in zip(rows, schedule, histories(schedule), strict=True):
            issued = info["issued_on"]
            m = date.fromisoformat(info["reference_month"] + "-01")
            while cursor < end:
                old_t, old = batches[cursor]
                if old:
                    for g, pool in pools.items():
                        fits[g].update(prior.settle(cal, old_t, old, pool, m, issued))
                cursor += 1
            models = {g: f.model() for g, f in fits.items()}
            market = market_at(ref, m, issued)
            cells = w["cities"]
            noise = instability(cal, ref, m, issued, cells)
            batch = {
                k: features(cells[k], market, v)
                for k, v in noise.items()
                if cells[k]["forecast_sign"]["A"]
            }
            for k, c in cells.items():
                group = ids[k]
                f, scores = decide(c, models[group], batch.get(k))
                cells[k] = {**project(c, f), "odds": scores, "trained": fits[group].n}
            batches.append((w["origin"], batch))
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        prior.Study.extra_checks(stats, transfer, checks)
        for name, g in (("joint", stats["joint"]), ("market16", transfer["market16"])):
            checks[name + "_city_risk"] = g["all"]["audit"]["odds"]["drop_city"] > 0
        return {}


def matched(results, cal):
    """Diagnose the fixed parent's residuals, never used by replay."""

    def rows(name):
        return results[name]["all"]["audit"]["odds"]["records"]

    def tick(row):
        m = date.fromisoformat(row[2] + "-01")
        return prices(cal, m, row[1], 1, row[3])[0] - 1000

    def residual(row):
        return row[4] - row[5]["B"]

    def summary(data):
        n = len(data)
        return {
            "n": n,
            "gap": fsum(v for _, _, v in data) / n if n else None,
        }

    targets = ("primary", "external")
    excluded = {r[1] for name in targets for r in rows(name)}
    pool = defaultdict(list)
    for r in rows("joint"):
        if r[1] not in excluded:
            pool[r[0]].append((tick(r), residual(r)))
    result = {}
    for name in targets:
        data = []
        cities = Counter()
        for r in rows(name):
            t, k = r[:2]
            u = tick(r)
            matches = [v for x, v in pool[t] if x * u > 0 and abs(x - u) <= 1]
            if matches:
                gap = residual(r) - fsum(matches) / len(matches)
                data.append((t[:4], k, gap))
                cities[k] += gap
        drop = max(cities, key=lambda k: abs(cities[k]), default=None)
        result[name] = {
            "total": len(rows(name)),
            "all": summary(data),
            "without_2021": summary([r for r in data if r[0] != "2021"]),
            "removed": drop,
            "drop_city": summary([r for r in data if r[1] != drop]),
            "years": {
                y: summary([r for r in data if r[0] == y])
                for y in sorted({r[0] for r in data})
            },
        }
    return result
