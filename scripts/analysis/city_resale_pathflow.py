"""Vintage-frozen monthly demand and credit features for market risk only."""

from collections import deque
from datetime import date, timedelta
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_origintrace as trace
from . import city_resale_pathrank as rank
from . import city_resale_pathrisk as risk
from .city_credit import signal
from .city_resale_flatfill import history
from .city_resale_pathpart import predict
from .city_resale_votetwin import CLOCK
from .run_city_buyer_funds import latest

FIELDS = ("residential_yoy_tenths", "deposit_yoy_tenths", "mortgage_yoy_tenths")
WIDTH = {"B": 3, "C": 5, "D": 6, "P": 7}
DELAYS = ("lag_sales", "lag_credit", "lag_both")


def sales(rows, w):
    new = latest(rows, w["origin"], w["issued_on"])
    if not new:
        return {"state": "absent", "value": None}
    m = date.fromisoformat(new["observation_month"] + "-01")
    if str(m)[:7] >= w["origin"][:7] or new["public_by_day"] >= w["issued_on"]:
        raise ValueError("invalid sales release")
    stamp = {"month": str(m)[:7], "public": new["public_by_day"]}
    prior = str(add_months(m, -1))[:7]
    old = next(
        (
            r
            for r in rows
            if r["observation_month"] == prior and r["public_by_day"] < w["issued_on"]
        ),
        None,
    )
    if m.month == 1 or old is None:
        return dict(stamp, state="no_pair", value=None)
    if any(v[k] is None for v in (old, new) for k in FIELDS):
        return dict(stamp, state="missing_field", value=None)
    changes = [new[k] - old[k] for k in FIELDS]
    votes = [int(d > 1) - int(d < -1) for d in changes]
    return dict(
        stamp,
        state="usable",
        prior_day=old["public_by_day"],
        votes=votes,
        value=mean(votes),
    )


def releases(rows, calendar, w):
    day = date.fromisoformat(w["issued_on"])
    c = signal(calendar, day - timedelta(days=1))
    if c["month"] and c["visible_on"] >= w["issued_on"]:
        raise ValueError("invalid credit release")
    credit = c["sign"] if c["state"] in ("usable", "rounding") else None
    return {"sales": sales(rows, w), "credit": dict(c, value=credit)}


def design(report, old):
    a, b = (report[key]["value"] for key in ("sales", "credit"))
    x, y = (old[key]["value"] for key in ("sales", "credit"))

    def row(u, v):
        return [
            int(u is not None),
            int(v is not None),
            0 if u is None else u,
            0 if v is None else v,
        ]

    return {
        "P": row(a, b),
        "lag_sales": row(x, b),
        "lag_credit": row(a, y),
        "lag_both": row(x, y),
    }


def vector(x, h, values):
    a, b, u, v = values
    return np.array([*x, a, b, -h * u / 2, -h * v / 2])


def statistics(features, labels, pool, values):
    ids = sorted(pool.intersection(features))
    rows = [features[k] for k in ids]
    stats = np.zeros((7, 8))
    for h in (-1, 1):
        batch = [labels[k] for k in ids if features[k][0] == h]
        if batch:
            x = vector(rank.exposure(h, rows), h, values)
            stats += x[1] * np.outer(x, [*x, mean(batch)])
    return rank.sufficient(features, labels, pool), stats


def fit(book):
    recent, _, slopes = rank.fit([v for v, _ in book])
    agg = np.sum([v for _, v in book], axis=0)
    betas = {}
    for a, n in WIDTH.items():
        penalty = np.eye(n)
        penalty[0, 0] = 0
        betas[a] = np.linalg.solve(agg[:n, :n] + penalty, agg[:n, -1])
    return recent, slopes["P"], betas


def score(book, f, members, ids, values):
    model = fit(book)
    rows = [f[k] for k in sorted(members.intersection(f))]
    exposures = {h: rank.exposure(h, rows) for h in (-1, 1)}
    full = {
        key: {h: vector(x, h, v) for h, x in exposures.items()}
        for key, v in values.items()
    }
    preds = {}
    for k in ids:
        if k not in f:
            continue
        item = predict(model, full["P"], f, members, k)
        for key in DELAYS:
            item["scores"][key] = predict(model, full[key], f, members, k)["scores"][
                "P"
            ]
        preds[k] = item
    return preds


def replay(panel, stage, cal, frozen, plans, records, credit):
    g = panel[stage]
    seq = g["windows"]
    donors = set(g["groups"]["donors"] + g["groups"]["market16"])
    books = {k: deque(maxlen=36) for k in plans}
    archive = {}
    cursor = 26
    tape = []
    prev = None
    for i, (w, parent) in enumerate(zip(seq, frozen, strict=True)):
        days = history(cal, w, 2 if stage == "initial" else 1)
        at = date.fromisoformat(w["issued_on"])
        current = releases(records, credit, w) if i >= 25 else None
        preds = {}
        if i >= 26:
            calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
            ticks = {k: tuple(cal[q][1][k] for q in days) for k in calls}
            f = rank.inputs(risk.states(panel, stage, i), calls, ticks, g["groups"])
            values = design(current, prev)
            archive[i] = f, values["P"]
            while cursor < i and risk.ready(seq[cursor], days[-1], at, cal):
                past, available = archive.pop(cursor)
                labels = rank.mature(seq[cursor], past, donors, cal, days[-1], at)
                for name, (_, members) in plans.items():
                    books[name].append(statistics(past, labels, members, available))
                cursor += 1
            for name, (ids, members) in plans.items():
                if set(ids) & members:
                    raise ValueError("training overlap")
                if len(books[name]) == 36:
                    preds.update(score(books[name], f, members, ids, values))
        prev = current
        last = cursor - 1 if cursor > 26 else None
        if (
            parent["origin"] != w["origin"]
            or parent["last"] != last
            or preds.keys() != parent["rows"].keys()
        ):
            raise ValueError("different coverage or maturity")
        cells = {}
        for k, c in w["cities"].items():
            v = preds.get(k)
            if v and abs(v["scores"]["B"] - parent["rows"][k][3]) > 1e-11:
                raise ValueError("different market control")
            info = {"actions": v["actions"]} if v and v["actions"] else None
            cells[k] = dict(trace.apply(c, info), estimate=v)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "last": last,
                "report": current,
            }
        )
    return tape
