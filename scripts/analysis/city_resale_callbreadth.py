"""Separate a city contradicting its price from a broad early directional call."""

from collections import Counter, defaultdict
from datetime import date
from math import fsum

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_localnoise as prior
from . import city_resale_peerodds as risk
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_erroranalog import membership
from .city_resale_identity import histories
from .city_resale_pairrisk import market_at

COLUMNS = {
    "C": risk.BASE,
    "Y": (*risk.BASE, 6),
    "P": (*risk.BASE, 7),
    "H": (*risk.BASE, 6, 8),
    "B": (*risk.BASE, 6, 7),
}


def breadth(cells, ids):
    totals = Counter()
    groups = defaultdict(Counter)
    for k, c in cells.items():
        a = c["forecast_sign"]["A"]
        p = direction(c["ticks"][0] - 1000)
        votes = {"F": a, "X": a if a * p < 0 else 0, "M": p, "n": 1}
        groups[ids[k]].update(votes)
        totals.update(votes)
    result = {}
    for g, local in groups.items():
        n = totals["n"] - local["n"]
        if not n:
            raise ValueError("no other forecast group")
        result[g] = tuple((totals[i] - local[i]) / n for i in "FXM")
    return result


class Fit(risk.Fit):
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


def tally(cells):
    result = Counter()
    for c in cells:
        f = c["forecast_sign"]
        gain = -f["A"] * c["observed_sign"]
        result.update(n=1, right=int(gain > 0), wrong=int(gain < 0), net=gain)
    return dict(result)


def partition(cells):
    groups = defaultdict(list)
    actions = defaultdict(list)
    for c in cells:
        f = c["forecast_sign"]
        old = f["R"] != f["A"]
        new = f["B"] != f["A"]
        if old or new:
            tag = "kept" if new and old else "added" if new else "removed"
            actions[tag].append(c)
        if f["A"] * (c["ticks"][0] - 1000) < 0:
            tag = ",".join(str(direction(v)) for v in c["breadth"][:2])
            groups[tag].append(c)
    return {
        "actions": {k: tally(g) for k, g in actions.items()},
        "conflict": {
            k: {**tally(g), **{a: fsum(c["odds"][a] for c in g) for a in "BC"}}
            for k, g in groups.items()
        },
    }


def audit(rows):
    out = prior.audit(rows)
    scored = [
        (w["origin"], c) for w in rows for c in w["cities"].values() if c.get("odds")
    ]
    out["breadth"] = {
        "all": partition([c for _, c in scored]),
        "without_2021": partition([c for t, c in scored if t[:4] != "2021"]),
        "records": [
            [w["origin"], k, *c["breadth"]]
            for w in rows
            for k, c in w["cities"].items()
            if c.get("odds")
        ],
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
                        fits[g].update(risk.settle(cal, old_t, old, pool, m, issued))
                cursor += 1
            models = {g: f.model() for g, f in fits.items()}
            market = market_at(ref, m, issued)
            cells = w["cities"]
            votes = breadth(cells, ids)
            batch = {}
            ready = add_months(m, -38) >= max(min(cal), min(ref))
            for k, c in cells.items():
                group = ids[k]
                side = c["forecast_sign"]["A"]
                signal = tuple(side * v for v in votes[group])
                if ready and side:
                    base = prior.features(c, market, (0, 0))[:6]
                    batch[k] = (*base, *signal)
                f, scores = decide(c, models[group], batch.get(k))
                if fits[group].n != c["trained"] or bool(scores) != bool(c["odds"]):
                    raise ValueError("changed training schedule")
                cells[k] = {**project(c, f), "odds": scores, "breadth": signal}
            batches.append((w["origin"], batch))
        return rows


def reconcile(result, parent):
    risk.reconcile(result)
    for stage, data in result.items():
        for section in ("results", "transfer"):
            for name, g in data[section].items():
                for period in ("all", "recent"):
                    old = parent[stage][section][name][period]["audit"]["odds"][
                        "records"
                    ]
                    audit = g[period]["audit"]
                    rows = audit["odds"]["records"]
                    for a, b in zip(rows, old, strict=True):
                        if (
                            a[:5] != b[:5]
                            or a[6:] != b[6:]
                            or abs(a[5]["C"] - b[5]["C"]) > 1e-10
                        ):
                            raise ValueError("changed probability control")
                    parts = audit["breadth"]["all"]["actions"]
                    net = {
                        k: parts.get(k, {}).get("net", 0)
                        for k in ("kept", "removed", "added")
                    }
                    pairs = g[period]["pairs"]
                    if (
                        net["kept"] + net["added"] != pairs["B-A"]["net"]
                        or net["added"] - net["removed"] != pairs["B-R"]["net"]
                    ):
                        raise ValueError("unmatched revisions")
