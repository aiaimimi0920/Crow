"""Within-month ranking of rebound candidates using observed resale size indices."""

from collections import defaultdict
from datetime import date
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_resale_centres import ROSTER
from .city_resale_netflat import certain
from .city_resale_timingcap import leader, prefix
from .city_reversal_metrics import paired

ARMS = "NBDSMLT"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
ORDER = ("total", "small", "medium", "large", "small_gap", "medium_gap", "large_gap")


def feature(seq, monthly):
    if certain(seq) >= 0 or any(None in row for row in monthly):
        return None
    cols = list(zip(*monthly, strict=True))
    t = prod(seq)
    raw = [prod(v) for v in cols]
    return [t, *raw, *(v - t for v in raw)], [certain(v) > 0 for v in cols]


def leaders(features):
    eligible = {k: f for k, f in features.items() if k in ROSTER}
    result = {}
    for arm, idx, gate in (
        ("T", 0, None),
        ("B", 4, 0),
        ("S", 1, 0),
        ("M", 5, 1),
        ("L", 6, 2),
    ):
        top = leader({k: f[0][idx] for k, f in eligible.items()})
        if top and (gate is None or eligible[top][1][gate]):
            result[arm] = top
    return result


def signals(cal, sizes, info, cells):
    m = date.fromisoformat(info["reference_month"] + "-01")
    months = [add_months(m, j) for j in (-2, -1, 0)]
    features = {}
    for k, c in cells.items():
        if c["forecast_sign"]["B"] >= 0:
            continue
        seq = prices(cal, m, k, 3, info["issued_on"])
        f = feature(seq, [sizes[t][k] for t in months])
        if f:
            features[k] = f
    return features


def replay(windows, clock, book, ids, train):
    data, (pair, sizes) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        features = signals(pair[0], sizes, clock[t], w["cities"])
        choices = leaders(features)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            p.update({a: -d / 2 for a, top in choices.items() if top == k})
            cells[k] = {**project(c, p), "size": features.get(k)}
        out.append({"origin": t, "cities": cells})
    return out


def discrimination(months):
    pairs = half = bound = 0
    macro = []
    for vs in months:
        bound += prefix(vs)
        up = [v for v, y in vs if y > 0]
        down = [v for v, y in vs if y < 0]
        if up and down:
            count = len(up) * len(down)
            wins = sum(2 * (a > b) + (a == b) for a in up for b in down)
            macro.append(wins / (2 * count))
            pairs += count
            half += wins
    return {
        "mixed_months": len(macro),
        "pairs": pairs,
        "month_auc": mean(macro) if macro else None,
        "pair_auc": half / (2 * pairs) if pairs else None,
        "upper_only": bound,
    }


def ranks(candidates, start, restricted):
    pool = [
        r for r in candidates if r[0] >= start and (not restricted or r[1] in ROSTER)
    ]
    metrics = {}
    for i, name in enumerate(ORDER):
        groups = defaultdict(list)
        for t, _, scores, y in pool:
            groups[t].append((scores[i], y))
        metrics[name] = discrimination(groups.values())
    return {
        "n": len(pool),
        "rises": sum(row[-1] > 0 for row in pool),
        "metrics": metrics,
    }


def audit(rows):
    by = defaultdict(list)
    candidates = []
    events = []
    last = {}
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for name in trend.periods(t):
            by[name].extend(cs.values())
        if t >= "2022-01":
            by["post"].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            if c["size"]:
                candidates.append([t, k, c["size"][0], c["observed_sign"]])
            p = c["forecast_sign"]
            if p["B"] != p["D"]:
                events.append([t, k, c["observed_sign"]])
                if k not in last or i - last[k] >= 6:
                    last[k] = i
                    by["spaced"].append(c)
    return {
        "ranks": {
            era + "/" + tag: ranks(candidates, start, tag == "roster")
            for era, start in (("all", "2013-05"), ("post", "2022-01"))
            for tag in ("any", "roster")
        },
        "events": events,
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    g = stats["joint"]["all"]
    for a in "SMLT":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    z = g["audit"]["slices"].get("spaced")
    checks["spaced"] = bool(z and z["B"]["net"] > z["D"]["net"])
    for name, b in {**stats, **transfer}.items():
        checks[name + "_recent_vs_D"] = b["recent"]["pairs"]["B-D"]["net"] > 0
        q = b["all"]["audit"]["slices"]["post"]
        checks[name + "_post_vs_D"] = q["B"]["net"] > q["D"]["net"]
    return {}
