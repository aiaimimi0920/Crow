"""Learn cross-sectional preferences without estimating a market-wide class rate."""

from collections import Counter, defaultdict
from datetime import date
from math import log, prod, sqrt, tanh

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_blindwave import selection
from .city_resale_ceiling import band
from .city_resale_identity import histories
from .city_reversal_metrics import paired

ARMS = "NBDRCFV"
PAIRS = (
    tuple(a + "-N" for a in ARMS[1:])
    + tuple("B-" + a for a in ARMS[2:])
    + tuple(a + "-D" for a in ARMS[3:])
)
FITS = "BRCF"
MIN_MONTHS = 24


def vector(books, w, k, d):
    m = date.fromisoformat(w["reference_month"] + "-01")
    if not direction(d) or add_months(m, -5) < min(books[0]):
        return None
    values = [direction(d), tanh(d / 2)]
    for cal in books:
        seq = prices(cal, m, k, 6, w["issued_on"])
        values.extend(
            tanh(100 * log(prod(seq[-n:]) / 1000**n) / sqrt(n)) for n in (1, 3, 6)
        )
    return np.array(values)


def contrasts(x, labels, keys):
    up = [x[k] for k in keys if x[k] is not None and labels[k]["observed_sign"] == 1]
    down = [x[k] for k in keys if x[k] is not None and labels[k]["observed_sign"] == -1]
    if not up or not down:
        return None
    return (np.asarray(up)[:, None] - np.asarray(down)[None, :]).reshape(-1, 8)


def fit(x, weights, prior):
    beta = prior.copy()
    unit = np.eye(len(prior))

    def objective(b):
        return weights @ np.logaddexp(0, -(x @ b)) + 0.5 * np.sum((b - prior) ** 2)

    for _ in range(40):
        prob = np.exp(-np.logaddexp(0, x @ beta))
        gradient = beta - prior - x.T @ (prob * weights)
        if np.max(np.abs(gradient)) < 1e-8:
            return beta
        curvature = prob * (1 - prob) * weights
        step = np.linalg.solve(unit + (x.T * curvature) @ x, gradient)
        current = objective(beta)
        for _ in range(30):
            if objective(beta - step) <= current - 0.01 * (gradient @ step) + 1e-12:
                beta -= step
                break
            step *= 0.5
        else:
            raise ValueError("unresolved pairwise descent")
    raise ValueError("pairwise model did not converge")


def estimate(history, arm):
    if len(history) < MIN_MONTHS:
        return None
    columns = {
        "B": slice(None),
        "F": slice(None),
        "C": slice(2, None),
        "R": slice(0, 5),
    }[arm]
    x = np.concatenate([v for _, v in history])[:, columns]
    weights = np.concatenate([np.full(len(v), 1 / len(v)) for _, v in history])
    prior = np.zeros(8)
    prior[0] = 1
    beta = np.zeros(8)
    beta[columns] = fit(x, weights, prior[columns])
    return beta


def match(x, keys, beta):
    if beta is None:
        return {}
    scores = {k: float(x[k] @ beta) for k in keys if x[k] is not None}
    down = sorted((k for k in scores if x[k][0] < 0), key=lambda k: (-scores[k], k))
    up = sorted((k for k in scores if x[k][0] > 0), key=lambda k: (scores[k], k))
    links = {}
    for i in range(min(len(down), len(up))):
        a, b = down[i], up[i]
        if scores[a] - scores[b] <= 1e-8:
            break
        links[a] = b
        links[b] = a
    return links


def replay(windows, clock, book, ids, train):
    baseline = trend.replay(windows, clock, book, ids, train)
    pools = defaultdict(list)
    for k, g in ids.items():
        pools[g if g in train else "validation"].append(k)
    donors = {
        g: sorted(k for k, v in ids.items() if v in train and v != g) for g in pools
    }
    records = {g: ([], []) for g in pools}
    cutoff = histories([clock[w["origin"]] for w in windows])
    cursor = 0
    tape = []
    out = []
    for w, z, stop in zip(windows, baseline, cutoff, strict=True):
        while cursor < stop:
            past = windows[cursor]
            for g, keys in donors.items():
                sample = contrasts(tape[cursor], past["cities"], keys)
                if sample is not None:
                    records[g][0].append((past["origin"], sample))
                    subset = sample[sample[:, 0] != 0]
                    if len(subset):
                        records[g][1].append((past["origin"], subset))
            cursor += 1
        t = w["origin"]
        d = {k: c["forecast_pct"]["B"] for k, c in z["cities"].items()}
        x = {k: vector(book[1], clock[t], k, v) for k, v in d.items()}
        tape.append(x)
        cells = {}
        for g, keys in pools.items():
            fits = {}
            links = {}
            for arm in FITS:
                training = records[g][int(arm == "F")]
                beta = estimate(training, arm)
                fits[arm] = [
                    len(training),
                    training[-1][0] if training else None,
                    beta.tolist() if beta is not None else None,
                ]
                links[arm] = match(x, keys, beta)
            for k in keys:
                c = w["cities"][k]
                p = {
                    "N": c["forecast_pct"]["N"],
                    "D": d[k],
                    "V": -d[k] if k in links["B"] else d[k],
                }
                p.update({a: d[m.get(k, k)] for a, m in links.items()})
                cells[k] = {
                    **project(c, p),
                    "pool": g,
                    "fit": fits,
                    "links": {a: m[k] for a, m in links.items() if k in m},
                }
            for arm in FITS:
                if sorted(cells[k]["forecast_pct"][arm] for k in keys) != sorted(
                    d[k] for k in keys
                ):
                    raise ValueError("invalid pool exchange")
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    batches = defaultdict(list)
    events = []
    fits = {}
    mistakes = defaultdict(Counter)
    paired_gain = Counter()
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        fits[t] = {}
        cs = w["cities"]
        for label in trend.periods(t):
            by[label].extend(cs.values())
        for k, c in cs.items():
            g = c["pool"]
            fits[t][g] = c["fit"]
            side = c["forecast_sign"]["D"]
            by[band(c)].append(c)
            if side:
                batches[(t, g), side].append(c)
                if side * c["observed_sign"] < 0:
                    mistakes[t, g][side] += 1
            if c["links"]:
                events.append([t, k, c["links"]])
            for a, j in c["links"].items():
                if side < 0 and j in cs:
                    paired_gain[
                        f"{a}_{c['observed_sign'] - cs[j]['observed_sign']}"
                    ] += 1
    choice = selection(batches, "B")
    monthly = Counter()
    for (t, _), gain in choice["monthly"].items():
        monthly[t] += gain
    choice["monthly"] = dict(monthly)
    choice["drop_one"] = choice["actual"] - max(monthly.values(), default=0)
    return {
        "events": events,
        "fits": fits,
        "paired_gain": dict(paired_gain),
        "potential_pairs": sum(min(v[1], v[-1]) for v in mistakes.values()),
        "selection": choice,
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        for period in ("all", "recent"):
            section = g[period]
            if (
                section["pairs"]["B-D"]["net"]
                != section["audit"]["selection"]["actual"]
            ):
                raise ValueError("unreconciled pool totals")
            checks[name + "_" + period + "_swap"] = section["pairs"]["B-D"]["net"] > 0
    return {}
