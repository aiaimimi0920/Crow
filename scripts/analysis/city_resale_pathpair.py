"""Transfer and recency checks on fixed reversal alerts, without city self-labels."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from statistics import mean

from . import city_resale_origintrace as trace
from . import city_resale_pathrisk as risk
from .city_resale_votetwin import CLOCK


def spaced(months, newest):
    keep = []
    for i in sorted(months, reverse=newest):
        if not keep or abs(i - keep[-1]) >= 6:
            keep.append(i)
    return keep


def majority(values):
    return len(values) >= 6 and 2 * sum(values) > len(values)


def plan(first, other, last):
    if not first or max(first) > last or (other and max(other) > last):
        raise ValueError("unavailable training month")
    forward, backward = (spaced(first, desc) for desc in (False, True))
    replicate = majority(other.values())
    fresh = max(first) > last - 12
    clear = all(majority([first[x] for x in seq]) for seq in (forward, backward))
    flags = "".join(
        a
        for a, yes in zip(
            "PBCD",
            (replicate, fresh, clear, replicate and fresh and clear),
            strict=True,
        )
        if yes
    )
    return {
        "actions": flags,
        "forward": forward,
        "backward": backward,
        "delay": last - max(first),
        "first": [[i, str(x)] for i, x in first.items()],
        "other": [[i, str(x)] for i, x in other.items()],
    }


def rates(pool, key, seq, features, last, cal, m, issued):
    book = defaultdict(list)
    for i in range(20, last + 1):
        risk.learn(book, i, seq[i], features[i], pool, cal, m, issued)
    return {i: x for i, x, _ in book[key]}


def replay(panel, stage, cal, baseline):
    g = panel[stage]
    groups = g["groups"]
    seq = g["windows"]
    trained = set(groups["donors"])
    separate = set(groups["market16"])
    if trained & separate or (trained | separate) & (
        set(groups["primary"]) | set(groups["external"])
    ):
        raise ValueError("non-exclusive donors")
    features = {}
    tape = []
    for i, (w, anchor) in enumerate(zip(seq, baseline, strict=True)):
        if i >= 20:
            features[i] = risk.states(panel, stage, i)
        m = date.fromisoformat(w["reference_month"] + "-01")
        issued = date.fromisoformat(w["issued_on"])
        last = anchor["last"]
        cells = {}
        for k, c in w["cities"].items():
            p = anchor["cities"][k]["risk"]
            info = None
            if p and "P" in p["actions"]:
                key = features[i][k]
                pools = (trained, separate) if k in separate else (separate, trained)
                first, other = (
                    rates(pool - {k}, key, seq, features, last, cal, m, issued)
                    for pool in pools
                )
                if (
                    len(first) != p["months"]
                    or max(first) != p["last"]
                    or mean(first.values()) != p["rate"]
                ):
                    raise ValueError("different donor history")
                info = plan(first, other, last)
                info.update(
                    state=key,
                    source="donors" if k in separate else "market16",
                    last=last,
                )
            cells[k] = trace.apply(c, info)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    return tape


def evidence(rows, arm):
    pools = defaultdict(list)
    for r in rows:
        if arm and arm not in r["actions"]:
            continue
        key = r["source"], tuple(r["state"]), tuple(i for i, _ in r["first"])
        pools[key].append(r)
    first, all_rows = [], []
    for group in pools.values():
        day = min(r["origin"] for r in group)
        first.append(mean(r["net"] for r in group if r["origin"] == day))
        all_rows.append(mean(r["net"] for r in group))
    return {
        "unique": len(first),
        "first_equal": mean(first) if first else None,
        "all_equal": mean(all_rows) if all_rows else None,
    }


def overlap(rows):
    by_day = {r["origin"]: r for r in rows if r["city"] == "北京"}
    a, b = (by_day.get(t) for t in ("2022-12-12", "2026-04-12"))
    if not a or not b:
        return None
    x, y = (dict(r["first"]) for r in (a, b))
    common = x.keys() & y.keys()
    if (
        a["state"] != b["state"]
        or a["source"] != b["source"]
        or any(x[k] != y[k] for k in common)
    ):
        raise ValueError("different exposure")
    return {
        "intersection": len(common),
        "weight": str(Fraction(len(common), max(len(x), len(y)))),
    }
