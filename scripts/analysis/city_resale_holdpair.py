"""Audit duplicated wins when the same release changes two overlapping calls."""

from collections import Counter, defaultdict
from datetime import date
from statistics import mean

from . import city_resale_flowanchor as anchor
from . import city_resale_newturn as turn
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_handoff import clocks

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def decide(f, previous):
    d = f["D"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"], A=f["B"], Y=f["Y"])
    if previous:
        old = previous["B"]
        side = direction(old)
        if side * direction(previous["N"]) == -1 and side * direction(d) == -1:
            p.update(B=side * min(abs(old), abs(d)), C=old)
            if direction(p["A"]) == side:
                p["P"] = p["B"]
            else:
                p["R"] = p["B"]
    if p["P"] == d:
        p["H"] = p["A"]
    return p


def replay(windows, clock, book, ids, train):
    data, pair = book
    old = anchor.revisions(windows, data, pair, ids, train)
    prior = clocks(data[1], data[0])
    out = []
    for w in turn.replay(windows, clock, book, ids, train):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            earlier = old[t][k] if t in old else None
            p = decide(c["forecast_pct"], earlier["forecast_pct"] if earlier else None)
            cells[k] = project(c, p)
            if direction(p["B"]) != direction(p["D"]):
                cells[k]["early_score"] = [prior[t], earlier["observed_sign"]]
        out.append({"origin": t, "cities": cells})
    return out


def summarize(events):
    months = defaultdict(list)
    counts = Counter()
    spaced = []
    last = {}
    for t, k, early, late in events:
        counts[f"{early}/{late}"] += 1
        score = (early + late) / 2
        months[t].append(score)
        if k not in last or t - last[k] >= 7:
            spaced.append(score)
            last[k] = t
    blocks = []
    for t, values in sorted(months.items()):
        if not blocks or t - blocks[-1][1] >= 7:
            blocks.append([t, t, []])
        blocks[-1][1] = t
        blocks[-1][2].extend(values)
    net = sum(sum(v) for v in months.values())
    return {
        "outcomes": dict(counts),
        "union_net": net,
        "months": len(months),
        "month_average": mean(mean(v) for v in months.values()) if months else None,
        "episodes": [
            [
                str(date(a // 12, a % 12 + 1, 1))[:7],
                str(date(b // 12, b % 12 + 1, 1))[:7],
                len(v),
                sum(v),
            ]
            for a, b, v in blocks
        ],
        "episode_average": mean(mean(v) for _, _, v in blocks) if blocks else None,
        "without_best": net - max((sum(v) for _, _, v in blocks), default=0),
        "spaced_n": len(spaced),
        "spaced_net": sum(spaced),
    }


def audit(rows):
    audit = yearly.audit(rows)
    for a in "BP":
        events = []
        for w in rows:
            t = date.fromisoformat(w["origin"])
            for k, c in w["cities"].items():
                s = c["forecast_sign"][a]
                if s != c["forecast_sign"]["D"]:
                    _, earlier = c["early_score"]
                    events.append(
                        (
                            t.year * 12 + t.month - 1,
                            k,
                            s * earlier,
                            s * c["observed_sign"],
                        )
                    )
        audit["same_release_" + a] = summarize(events)
    return audit


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]["audit"]["same_release_B"]
    if z["months"]:
        checks["release_union"] = all(
            z[key] > 0 for key in ("without_best", "spaced_net", "episode_average")
        )
    return {}
