"""Compare weekly areas to their implied previous weeks and same-report peers."""

from collections import Counter
from fractions import Fraction as Q
from statistics import median

import numpy as np

from .city_paired_study import month_counts
from .city_resale_shockproof import floor_after_shocks
from .city_resale_stockyear import comparable
from .city_resale_yearmean import update
from .city_reversal_metrics import paired


def bounds(row, scale):
    x, r = row
    if x <= 0:
        return {}
    now = (Q(2 * x - 1, 2), Q(2 * x + 1, 2))
    data = {"now": now}
    if r is None or 2 * (scale + r) <= 1:
        return data
    prior = tuple(
        v * 2 * scale / (2 * (scale + r) - h) for h, v in zip((-1, 1), now, strict=True)
    )
    data["prior"] = prior
    data["both"] = (now[0] + prior[0], now[1] + prior[1])
    return data


def compare(old, new, name):
    scale = {"BOC": 1000, "GJ": 100}[name]
    ratios = {}
    for k in sorted(old.keys() & new.keys()):
        a, b = bounds(old[k], scale), bounds(new[k], scale)
        if a and b:
            ratios[k] = {
                key: (v[0] / a[key][1], v[1] / a[key][0])
                for key, v in b.items()
                if key in a
            }
    return ratios


def side(lo, hi, ref=(1, 1)):
    return int(lo > ref[1]) - int(hi < ref[0])


def relative(ratios, k, field):
    peers = [r[field] for i, r in ratios.items() if i != k and field in r]
    if len(peers) < 4:
        return None
    center = tuple(median(column) for column in zip(*peers, strict=True))
    lo, hi = ratios[k][field]
    return side(lo, hi, center)


def evidence(ratios, k):
    if k not in ratios:
        return {}
    r = ratios[k]
    info = {a: side(*v) for a, v in r.items()}
    for field in ("now", "both"):
        if field in r:
            info["rel_" + field] = relative(ratios, k, field)
    return info


def decide(e, h):
    if not e or not h:
        return ""
    absolute = e["now"] == -h
    separate = absolute and e.get("prior") == -h
    rel = e.get("rel_both") == -h
    choices = (
        separate and rel,
        separate,
        e.get("both") == -h and rel,
        rel,
        absolute and e["rel_now"] == -h,
    )
    return "".join(k for k, ok in zip("PABCD", choices, strict=True) if ok)


def replay(g, reports, weekly):
    tape = []
    allowed = set(g["groups"]["joint"]) | set(g["groups"]["market16"])
    for w in g["windows"]:
        a, b = (reports[code] if code else None for code in w["reports"])
        ratios = {}
        name = None
        if a and b and comparable(a, b):
            name = a["source"]
            old, new = (weekly[x["code"]]["cities"] for x in (a, b))
            if not (old.keys() | new.keys()) <= allowed:
                raise ValueError("out-of-panel weekly cells")
            ratios = compare(old, new, name)
        cells = {}
        for k, c in w["cities"].items():
            e = evidence(ratios, k)
            flags = decide(e, c["forecast_sign"]["J"])
            cells[k] = {**update(c, flags), "flow": e}
        tape.append({**w, "cities": cells, "weekly_source": name})
    return tape


def ceiling(seq, members, field):
    def eligible(c):
        return field in c["flow"] if field != "agree" else "B" in c["flags"]

    days = tuple(w["origin"] for w in seq)
    mask = np.array([[eligible(w["cities"][k]) for k in members] for w in seq])
    miss = np.array(
        [
            [
                w["cities"][k]["forecast_sign"]["J"] * w["cities"][k]["observed_sign"]
                < 0
                for k in members
            ]
            for w in seq
        ]
    )
    gain = (mask & miss).astype(np.int64)
    total = gain.sum(axis=1)
    years: Counter = Counter()
    for day, n in zip(days, total, strict=True):
        years[day[:4]] += int(n)
    floor = floor_after_shocks(total[:, None] - gain)
    return {
        "covered": int(mask.sum()),
        "possible": int(total.sum()),
        "by_city": {
            k: int(n) for k, n in zip(members, gain.sum(axis=0), strict=True) if n
        },
        "after_city_and_months": int(floor.min()),
        "after_years": sum(sorted([0, 0, *years.values()])[:-2]),
        "block_lower_count": {
            b: float(np.quantile(month_counts(days, b) @ total, 0.025))
            for b in (12, 24)
        },
    }


def audit(seq, members):
    parts = {}
    for key in ("BOC", "GJ", "no_bs"):
        rows = [
            c
            for w in seq
            for k in members
            if (c := w["cities"][k])["flow"]
            and (
                k not in ("北京", "深圳")
                if key == "no_bs"
                else w["weekly_source"] == key
            )
        ]
        parts[key] = {a: paired(rows, a, "J") for a in "PABCD"}
    return {
        "subsets": parts,
        "hindsight": {
            field: ceiling(seq, members, field) for field in ("now", "both", "agree")
        },
        "events": [
            [w["origin"], k, c["forecast_sign"]["J"], c["observed_sign"]]
            for w in seq
            for k in members
            if "P" in (c := w["cities"][k])["flags"]
        ],
    }
