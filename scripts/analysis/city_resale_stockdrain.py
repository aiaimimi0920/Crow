"""Separate declining inventory from rising demand on matched weekly reports."""

from .city_resale_yearmean import update
from .city_reversal_metrics import paired


def decide(h, inventory, flow):
    if not h or not inventory or not inventory["valid"]:
        return ""
    old, now = inventory["old"], inventory["now"]
    crossing = h * (old[2] - 120) < 0 < h * (now[2] - 120)
    moving = h * (now[2] - old[2]) > 1
    supply = h * (old[0] - now[0]) > 1
    demand = flow is not None and h * (flow[0] - flow[1]) > 1
    p = crossing and supply and demand
    choices = (
        p,
        crossing and supply,
        crossing and demand,
        moving and supply and demand,
        p and flow[2] is not None and h * flow[2] < 0,
    )
    return "".join(a for a, on in zip("PABCD", choices, strict=True) if on)


def match(weekly, codes, k, inventory):
    if not inventory or not inventory["valid"]:
        return None
    old, now = (weekly[code] for code in codes)
    if any(r["source"] != inventory["source"] for r in (old, now)):
        raise ValueError("weekly source mismatch")
    if not all(k in r["cities"] for r in (old, now)):
        return None
    area = old["cities"][k][0]
    value, wow = now["cities"][k]
    if min(area, value) <= 0:
        return None
    return [area, value, wow]


def replay(g, weekly):
    tape = []
    for w in g["windows"]:
        cells = {}
        for k, c in w["cities"].items():
            inv = c["inventory"]
            flow = match(weekly, w["reports"], k, inv)
            flags = decide(c["forecast_sign"]["J"], inv, flow)
            cells[k] = {**update(c, flags), "inventory": inv, "weekly": flow}
        tape.append({**w, "cities": cells})
    return tape


def hindsight(rows):
    # Intervals are open. Check every endpoint and each gap in quarter-ticks.
    intervals = []
    for c in rows:
        if "C" not in c["flags"]:
            continue
        inv = c["inventory"]
        lo, hi = sorted((inv["old"][2], inv["now"][2]))
        gain = -c["forecast_sign"]["J"] * c["observed_sign"]
        intervals.append((4 * lo + 2, 4 * hi - 2, gain))
    tests = {x + d for a, b, _ in intervals for x in (a, b) for d in (0, 1)}
    return max([0] + [sum(g for a, b, g in intervals if a < x < b) for x in tests])


def audit(seq, members):
    rows = [
        (w["origin"], k, c)
        for w in seq
        for k in members
        if (c := w["cities"][k])["inventory"] and c["inventory"]["valid"]
    ]
    summary = {}
    for name in ("BOC", "GJ", "no_bs", "all"):
        part = [
            c
            for _, k, c in rows
            if name in ("all", c["inventory"]["source"])
            or (name == "no_bs" and k not in ("北京", "深圳"))
        ]
        matched = [c for c in part if c["weekly"]]
        summary[name] = {
            "eligible": len(part),
            "matched": len(matched),
            "possible_saves": sum(
                c["forecast_sign"]["J"] * c["observed_sign"] < 0 for c in matched
            ),
            "best_crossing_net_post_hoc": hindsight(part),
            "pairs": {a: paired(part, a, "J") for a in "PABCD"},
        }
    return {
        "subsets": summary,
        "events": [
            [t, k, c["flags"], c["forecast_sign"]["J"], c["observed_sign"]]
            for t, k, c in rows
            if c["flags"]
        ],
    }
