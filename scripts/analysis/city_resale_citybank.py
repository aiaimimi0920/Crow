"""Intraday local-bank contrasts at issuance; the matched audit uses outcomes only afterwards."""

from bisect import bisect_left
from datetime import date
from fractions import Fraction
from itertools import combinations, islice
from statistics import median

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_resale_citybank_source import CITIES, LARGE
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def quotes(data):
    if data["banks"].keys() != (CITIES | LARGE).keys():
        raise ValueError("unexpected bank universe")
    return {
        k: {d: Fraction(c, o) for d, (o, c) in bank["cents"].items()}
        for k, bank in data["banks"].items()
    }


def votes(own, comparison):
    daily = [int(a > b) - int(a < b) for a, b in zip(own, comparison, strict=True)]
    return [sum(daily[i : i + 7]) for i in (0, 7, 14)]


def signal(days, prices, at):
    if at > days[-1]:
        raise ValueError("review last quote")
    end = bisect_left(days, at)
    if end < 42:
        return None
    window = days[end - 21 : end]
    eligible = {
        k: [q[d] for d in window]
        for k, q in prices.items()
        if next(islice(q, 20, 21), window[0]) < window[0] and q.keys() >= set(window)
    }
    names = sorted(eligible.keys() - LARGE.keys())
    if not LARGE.keys() <= eligible.keys() or len(names) < 3:
        return None

    def benchmark(peers):
        return [median(eligible[j][i] for j in peers) for i in range(21)]

    big = benchmark(LARGE)
    bank = {}
    for k in names:
        local = benchmark([j for j in names if j != k])
        bank[k] = [votes(eligible[k], comp) for comp in (big, local)]
    return {"start": window[0], "last": window[-1], "votes": bank}


def candidate(h, tick, parts):
    if h * (tick - 1000) >= 0:
        return None
    b, c = [min(-h * x for x in v) for v in parts]
    same = all(x * h > 0 for part in parts for x in part)
    flags = (min(b, c) > 0, b > 0, c > 0, same)
    return {
        "big": b,
        "peer": c,
        "actions": "".join(a for a, f in zip("PBCD", flags, strict=True) if f),
    }


def replay(g, cal, lag, data):
    prices = quotes(data)
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        q = signal(data["days"], prices, w["issued_on"])
        rows = {}
        if q:
            for k, c in w["cities"].items():
                if k not in q["votes"]:
                    continue
                rec = candidate(c["forecast_sign"]["A"], cal[m][1][k], q["votes"][k])
                if rec:
                    rows[k] = rec
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "quotes": q}
        )
    return tape


def compare(w, cal, exclude):
    month = add_months(date.fromisoformat(w["reference_month"] + "-01"), 1)
    if str(cal[month][0]) <= w["issued_on"]:
        raise ValueError("next table already known")
    ranks = {}
    results = {}
    for k, parts in w["quotes"]["votes"].items() if w["quotes"] else ():
        if k not in w["cities"] or k == exclude:
            continue
        r = w["cities"][k]
        h = r["forecast_sign"]["A"]
        if h:
            ranks[k] = (h, sum(parts[1]))
            y = r["observed_pct"]
            results[k] = np.array(
                [
                    (cal[month][1][k] - 1000) / 10,
                    y,
                    r["observed_sign"],
                    y - r["forecast_pct"]["A"],
                ]
            )
    pairs = []
    for i, j in combinations(ranks, 2):
        a, b = ranks[i], ranks[j]
        if a[0] == b[0] and a[1] != b[1]:
            pairs.append(results[i] - results[j] if a > b else results[j] - results[i])
    return {"n": len(pairs), "mean": np.mean(pairs, axis=0).tolist() if pairs else None}


def mechanism(tape, cal, exclude=None, start=""):
    by = {w["origin"]: compare(w, cal, exclude) for w in tape if w["origin"] >= start}
    active = np.array([v["n"] > 0 for v in by.values()])
    out = {
        "contrasts": by,
        "months": int(active.sum()),
        "pairs": sum(v["n"] for v in by.values()),
    }
    if not active.any():
        return dict(out, empty=4000, mean=None, ci=None)
    n = len(by)
    matrix = np.array([v["mean"] or [0] * 4 for v in by.values()])
    starts = np.random.default_rng(20261216).integers(n, size=(4000, (n + 11) // 12))
    samples = ((starts[:, :, None] + np.arange(12)) % n).reshape(4000, -1)[:, :n]
    counts = active[samples].sum(axis=1)
    keep = counts > 0
    draws = matrix[samples[keep]].sum(axis=1) / counts[keep, None]
    return dict(
        out,
        empty=int((~keep).sum()),
        mean=matrix[active].mean(axis=0).tolist(),
        ci=np.quantile(draws, [0.025, 0.975], axis=0).tolist() if keep.any() else None,
    )
