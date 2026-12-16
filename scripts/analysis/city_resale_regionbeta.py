"""City-specific loadings on an external market and residual local movement."""

from collections import Counter
from math import copysign, expm1, log1p
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_yearmean import update


def fit(y, x, z):
    levels = np.stack((y, x, z))
    centers = levels.mean(axis=1)
    own, market, peer = levels - centers[:, None]
    power = market @ market
    if power < 1e-20:
        return None
    a = (market @ own) / power
    c = (market @ peer) / power
    residual = peer - c * market
    variance = residual @ residual
    if variance < 1e-20:
        return None
    b = (residual @ (own - a * market)) / variance
    return [float(v) for v in (*centers, a, c, b)]


def project(params, outside, inside):
    y, x, z, a, c, b = params
    dx = outside - 6 * x
    base = 6 * y + a * dx
    return base, base + b * (inside - 6 * z - c * dx)


def actions(j, base, regional, peers, beta):
    if not j:
        return ""
    aligned = base * j >= 0
    turn = beta > 0 and regional * j < 0
    strong = abs(regional) > abs(j)
    choices = (
        aligned and turn and strong,
        turn and strong,
        not aligned and abs(base) > abs(j),
        aligned and turn,
        peers * j < 0 and abs(peers) > abs(j),
    )
    return "".join(k for k, on in zip("PABCD", choices, strict=True) if on)


def groups(mapping):
    keys = sorted(mapping)
    regions = np.array([mapping[k] for k in keys])
    return keys, [
        (regions != p, (regions == p) & (np.arange(len(keys)) != i))
        for i, p in enumerate(regions)
    ]


def predict(panel, forecasts, masks):
    result = {}
    for i, (outer, inner) in enumerate(masks):
        if not inner.any():
            continue
        params = fit(panel[i], panel[outer].mean(axis=0), panel[inner].mean(axis=0))
        if params is None:
            continue
        peers = float(forecasts[inner].mean())
        base, regional = project(params, float(forecasts[outer].mean()), peers)
        flags = actions(forecasts[i], base, regional, peers, params[-1])
        result[i] = {"fit": params, "M": base, "R": regional, "flags": flags}
    return result


def replay(g, cal, lag, mapping):
    keys, masks = groups(mapping)
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        past = [add_months(m, i) for i in range(-36, 0)]
        prediction = {}
        cs = w["cities"]
        if cs.keys() == mapping.keys() and past[0] >= min(cal):
            if any(str(cal[q][0]) > w["issued_on"] for q in past):
                raise ValueError("future prices in exposure fit")
            if all(mapping.keys() <= cal[q][1].keys() for q in past):
                panel = np.log(
                    np.array([[cal[q][1][k] for q in past] for k in keys]) / 1000
                )
                forecasts = np.array(
                    [log1p(cs[k]["forecast_pct"]["J"] / 100) for k in keys]
                )
                prediction = {
                    keys[i]: v for i, v in predict(panel, forecasts, masks).items()
                }
        cells = {
            k: update(c, prediction.get(k, {}).get("flags", "")) for k, c in cs.items()
        }
        tape.append({**w, "cities": cells, "exposures": prediction})
    return tape


def settle(seq, members, mapping):
    # Realized peer prices may be used only after all actions have been recorded.
    keys, masks = groups(mapping)
    rows = []
    for w in seq:
        if not w["exposures"]:
            continue
        cs = w["cities"]
        actual = np.array([log1p(cs[k]["observed_pct"] / 100) for k in keys])
        for i, k in enumerate(keys):
            if k not in members or k not in w["exposures"]:
                continue
            item = w["exposures"][k]
            outer, inner = masks[i]
            base, region = project(
                item["fit"], float(actual[outer].mean()), float(actual[inner].mean())
            )
            j = cs[k]["forecast_pct"]["J"]
            combo = (log1p(j / 100) + item["R"]) / 2
            amplitude = copysign(abs(100 * expm1(combo)), j) if combo and j else j
            values = {
                "J": j,
                "M": 100 * expm1(item["M"]),
                "R": 100 * expm1(item["R"]),
                "M_actual_peers": 100 * expm1(base),
                "R_actual_peers": 100 * expm1(region),
                "size_only": amplitude,
            }
            rows.append((cs[k], values, item["fit"][-1]))
    if not rows:
        return {"n": 0}
    return {
        "n": len(rows),
        "positive": sum(b > 0 for _, _, b in rows),
        "metrics": {
            a: {
                "hits": sum(direction(v[a]) == c["observed_sign"] for c, v, _ in rows),
                "mae_pp": mean(abs(v[a] - c["observed_pct"]) for c, v, _ in rows),
            }
            for a in rows[0][1]
        },
    }


def audit(seq, members, mapping):
    by_region: Counter = Counter()
    events = []
    for w in seq:
        for k in members:
            c = w["cities"][k]
            if "P" in c["flags"]:
                gain = -c["forecast_sign"]["J"] * c["observed_sign"]
                by_region[mapping[k]] += gain
                events.append([w["origin"], k, gain])
    net = by_region.total()
    return {
        "net": net,
        "drop_province": net - max([0, *by_region.values()]),
        "no_hubei": net - by_region["湖北"],
        "events": events,
        "all": settle(seq, members, mapping),
        "recent": settle(seq[-70:], members, mapping),
    }
