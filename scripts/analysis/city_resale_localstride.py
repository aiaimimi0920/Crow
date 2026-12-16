"""Audit disjoint six-month starts, visible signs, and connected local interventions."""

from collections import Counter
from math import fsum

from .city_direction_metrics import error, hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_misscope import majority, shown

PAIRS = ("S-N", "J-N", "S-J")


def restore(rows, book, events):
    active = {(t, k): y for t, k, flags, y, *_ in events if "S" in flags}
    if len(active) != sum("S" in e[2] for e in events):
        raise ValueError("duplicate event")
    result = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            j = f["J"]
            s = j
            if (t, k) in active:
                if j >= 0 or active.pop((t, k)) != c["observed_sign"]:
                    raise ValueError("inconsistent signed action")
                s = -j / 2
            y = c["observed_sign"]
            reverse = False
            if t in book:
                market, truth, _ = book[t]
                if (
                    w["issued_on"] != market["issued_on"]
                    or market["cities"][k]["observed_pct"] != c["observed_pct"]
                ):
                    raise ValueError("incompatible market clock")
                reverse = y * majority(truth, y) == -1
            cs[k] = {**project(c, {"N": f["N"], "J": j, "S": s}), "reverse": reverse}
        result.append({**w, "cities": cs})
    if active:
        raise ValueError("unmatched signing event")
    return result


def compare(cells):
    if not cells:
        return None
    h = {}
    e = {}
    shown_hits = {}
    for arm in "NJS":
        h[arm] = sum(hit(c, arm) for c in cells)
        e[arm] = fsum(error(c, arm) for c in cells)
        shown_hits[arm] = sum(
            c["observed_sign"] * shown(c["forecast_pct"][arm]) == 1 for c in cells
        )
    return {
        "n": len(cells),
        "hits": h,
        "display_hits": shown_hits,
        "pairs": {
            p: {
                "net": h[p[0]] - h[p[2]],
                "mae_delta_pp": (e[p[0]] - e[p[2]]) / len(cells),
            }
            for p in PAIRS
        },
    }


def connected(rows):
    blocks = []
    previous = -6
    for i, w in enumerate(rows):
        moves = [
            c
            for c in w["cities"].values()
            if c["forecast_sign"]["S"] != c["forecast_sign"]["J"]
        ]
        if not moves:
            continue
        if i - previous >= 6:
            blocks.append({"first": w["origin"], "n": 0, "net": 0, "sum_delta_pp": 0.0})
        group = blocks[-1]
        group["last"] = w["origin"]
        group["n"] += len(moves)
        group["net"] += sum(hit(c, "S") - hit(c, "J") for c in moves)
        group["sum_delta_pp"] += fsum(error(c, "S") - error(c, "J") for c in moves)
        previous = i
    return blocks


def audit(rows):
    cells = [c for w in rows for c in w["cities"].values()]
    large = [c for c in cells if abs(c["observed_pct"]) >= 1]
    phases = []
    for j in range(6):
        group = [
            c
            for w in rows
            if (int(w["origin"][5:7]) - 1) % 6 == j
            for c in w["cities"].values()
        ]
        phases.append(compare(group))
    rest = [
        c
        for w in rows
        if w["origin"][:7] not in ("2024-09", "2024-10") and w["origin"] < "2025-12"
        for c in w["cities"].values()
    ]
    total = compare(cells)
    wins = Counter()
    for pair, z in total["pairs"].items():
        vals = [q["pairs"][pair] for q in phases]
        if sum(d["net"] for d in vals) != z["net"]:
            raise ValueError("inconsistent disjoint groups")
        wins[pair] = sum(d["net"] > 0 and d["mae_delta_pp"] < 0 for d in vals)
    blocks = connected(rows)
    if sum(b["net"] for b in blocks) != total["pairs"]["S-J"]["net"]:
        raise ValueError("inconsistent block totals")
    return {
        "total": total,
        "large": compare(large),
        "against": compare([c for c in large if c["reverse"]]),
        "against_up": compare(
            [c for c in large if c["reverse"] and c["observed_sign"] == 1]
        ),
        "rest": compare(rest),
        "phases": phases,
        "wins": wins,
        "blocks": blocks,
        "drop_best": sum(b["net"] for b in blocks)
        - max([0, *[b["net"] for b in blocks]]),
    }


def evaluate(rows, book, prior):
    seq = restore(rows, book, prior["all"]["audit"]["calls"])
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "SJN":
            if z["scores"][k] != prior[tag]["scores"][k]:
                raise ValueError("different scores")
        z["audit"] = audit(batch)
        out[tag] = z
    return out
