"""Prequential reversal risk for published external peer signals."""

from collections import Counter
from datetime import date
from math import fsum, prod, tanh

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_peertail as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_erroranalog import membership
from .city_resale_identity import histories
from .city_resale_pairrisk import market_at

BASE = tuple(range(6))
COLUMNS = {
    "C": BASE,
    "B": (*BASE, 8),
    "Y": (*BASE, 6),
    "P": (*BASE, 7),
    "H": (*BASE, 6, 7),
}


def features(c, market):
    near, far, _ = c["tails"]
    a = c["forecast_pct"]["A"]
    s = direction(a)
    return (
        1,
        s,
        tanh(abs(a)),
        tanh(abs(c["ticks"][0] - 1000) / 5),
        s * market[0],
        s * market[1],
        float(1 - near),
        float(1 - far),
        float(far - near),
    )


def settle(cal, origin, batch, pool, now, issued):
    t = date.fromisoformat(origin).replace(day=1)
    end = add_months(t, 6)
    if end >= now or any(
        cal[add_months(t, i)]["public_by_day"] >= issued for i in range(1, 7)
    ):
        raise ValueError("unavailable peer risk label")
    return [
        (x, int(x[1] * (prod(prices(cal, end, k, 6)) - 10**18) < 0))
        for k, x in batch.items()
        if k in pool
    ]


class Fit:
    def __init__(self):
        self.n = 0
        self.xx = np.eye(9) * 6
        self.xx[0, 0] = 0
        self.xy = np.zeros(9)

    def update(self, pairs):
        if not pairs:
            return
        x, y = map(np.asarray, zip(*pairs, strict=True))
        self.xx += x.T @ x / len(pairs)
        self.xy += x.T @ y / len(pairs)
        self.n += 1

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


def summarize(records):
    if not records:
        return None
    y = [r[4] for r in records]
    stats = {}
    for arm in COLUMNS:
        values = [r[5][arm] for r in records]
        stats[arm] = {
            "sum": fsum(values),
            "brier": fsum((p - label) ** 2 for p, label in zip(values, y, strict=True))
            / len(y),
            "over": sum(p > 0.5 for p in values),
            "right": sum(p > 0.5 and label for p, label in zip(values, y, strict=True)),
        }
    monthly = Counter()
    for t, _, _, _, label, p, *_ in records:
        monthly[t] += (p["C"] - label) ** 2 - (p["B"] - label) ** 2
    return {
        "n": len(y),
        "flips": sum(y),
        "stats": stats,
        "monthly_saving": monthly,
        "drop_best": fsum(monthly.values()) - max([0, *monthly.values()]),
        "without_2021": fsum(v for k, v in monthly.items() if k[:4] != "2021"),
    }


def audit(rows):
    out = flow.audit(rows)
    records = []
    for w in rows:
        for k, c in w["cities"].items():
            if not c.get("odds"):
                continue
            y = int(c["forecast_sign"]["A"] * c["observed_sign"] < 0)
            near, far, _ = c["tails"]
            records.append(
                [
                    w["origin"],
                    k,
                    c["year_end"],
                    c["issued"],
                    y,
                    c["odds"],
                    near != far,
                    c["trained"],
                ]
            )
    out["odds"] = {
        "records": records,
        "all": summarize(records),
        "different": summarize([r for r in records if r[6]]),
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
                        fits[g].update(settle(cal, old_t, old, pool, m, issued))
                cursor += 1
            models = {g: f.model() for g, f in fits.items()}
            market = market_at(ref, m, issued)
            cells = w["cities"]
            batch = {k: features(c, market) for k, c in cells.items() if c["tails"]}
            for k, c in cells.items():
                group = ids[k]
                f, scores = decide(c, models[group], batch.get(k))
                cells[k] = {**project(c, f), "odds": scores, "trained": fits[group].n}
            batches.append((w["origin"], batch))
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        flow.extra_checks(stats, transfer, checks)
        for name, g in (stats | transfer).items():
            main = name in ("joint", "market16")
            for period in ("all", "recent"):
                score = g[period]["audit"]["odds"]["all"]["stats"]
                diff = score["C"]["brier"] - score["B"]["brier"]
                checks[name + "_" + period + "_risk"] = diff > 0 if main else diff >= 0
            if main:
                z = g["all"]
                odds = z["audit"]["odds"]
                a = odds["all"]
                s = a["stats"]
                part = odds["different"]
                checks[name + "_separate"] = bool(
                    part and part["stats"]["B"]["brier"] < part["stats"]["C"]["brier"]
                )
                checks[name + "_other_risk"] = all(
                    s["B"]["brier"] < s[k]["brier"] for k in "YPH"
                )
                checks[name + "_stable_risk"] = (
                    min(a["drop_best"], a["without_2021"]) > 0
                )
                checks[name + "_direction"] = (
                    min(z["pairs"]["B-" + k]["net"] for k in "CR") > 0
                )
        return {}


def reconcile(results):
    current = results["revision"]
    for scope in ("results", "transfer"):
        for name, g in current[scope].items():
            initial = results["initial"][scope][name]["all"]["audit"]["odds"]
            late = g["all"]["audit"]["odds"]
            first = {}
            records = initial["records"] + late["records"]
            for row in sorted(records, key=lambda r: r[3]):
                key = (row[1], row[2])
                if key in first and row[3] == first[key][3]:
                    raise ValueError("ambiguous first peer score")
                first.setdefault(key, row)
            late["first"] = summarize(list(first.values()))
            if name in ("joint", "market16"):
                s = late["first"]["stats"]
                current["checks"][name + "_first_risk"] = (
                    s["B"]["brier"] < s["C"]["brier"]
                )
