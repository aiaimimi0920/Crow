"""Within-month tests of direct quarterly confirmation versus annual assistance."""

from collections import defaultdict
from itertools import product
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_chainbox import certain
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def plan(a, bounds, info, ticks):
    h = direction(a)
    if not h or not bounds or any(certain(r["joint"]) != -h for r in bounds[:2]):
        return None
    direct = certain(bounds[1]["box"]) == -h
    flip = bool(info and "D" in info["actions"])
    if info and flip != (direction(a + info["shift"]) == -h):
        raise ValueError("different crossing")
    return {
        "actions": "".join(
            key
            for key, yes in zip(
                "PBCD",
                (direct and flip, not direct and flip, direct, flip),
                strict=True,
            )
            if yes
        ),
        "evidence": "M" if direct else "Y",
        "scored": info is not None,
        "quarter": prod(ticks) - 10**9,
        "a": a,
    }


def visible(w, lag, cal, estimates):
    days = history(cal, w, lag)
    table = estimates.get(w["reference_month"], {})
    if (
        table
        and max(str(cal[add_months(days[-1], -i)][0]) for i in range(24))
        > w["issued_on"]
    ):
        raise ValueError("unpublished window")
    return days, table


def replay(g, cal, estimates, lag, prior):
    tape = []
    for w in g["windows"]:
        days, table = visible(w, lag, cal, estimates)
        votes = prior.get(w["origin"], {})
        cells, rows = {}, {}
        for k, c in w["cities"].items():
            r = plan(
                c["forecast_pct"]["A"],
                table.get(k),
                votes.get(k),
                [cal[d][1][k] for d in days],
            )
            if r:
                rows[k] = r
            cells[k] = apply(c, r if r and r["actions"] else None)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def outside(t):
    return not "2020-07" <= t[:7] <= "2021-05"


def compare(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["origin"], direction(r["a"]), r["evidence"]].append(r)
    pairs = defaultdict(list)
    for (t, h, kind), left in by.items():
        if kind != "M":
            continue
        for a, b in product(left, by.get((t, h, "Y"), ())):
            diff = a["net"] - b["net"]
            small = (abs(a["a"]) < abs(b["a"])) - (abs(a["a"]) > abs(b["a"]))
            pairs[t].append(
                [
                    a["city"],
                    b["city"],
                    diff,
                    diff * small,
                    abs(a["quarter"]) > abs(b["quarter"]),
                ]
            )
    all_pairs = [p for seq in pairs.values() for p in seq]

    def average(i):
        if pairs:
            return mean(mean(p[i] for p in seq) for seq in pairs.values())
        return None

    return {
        "pairs": dict(pairs),
        "n": len(all_pairs),
        "months": len(pairs),
        "split": sum(abs(p[2]) == 2 for p in all_pairs),
        "stronger": sum(p[4] for p in all_pairs),
        "direct": average(2),
        "small": average(3),
        "sides": {
            e: {
                "n": sum(r["evidence"] == e for r in rows),
                "net": sum(r["net"] for r in rows if r["evidence"] == e),
            }
            for e in "MY"
        },
    }


def study(tape, keys):
    rows = []
    for w in tape:
        for k, r in w["rows"].items():
            if k in keys:
                y = w["cities"][k]["observed_sign"]
                rows.append(
                    dict(r, origin=w["origin"], city=k, net=-direction(r["a"]) * y)
                )
    out = {}
    for part, seq in (
        ("all", rows),
        ("outside", [r for r in rows if outside(r["origin"])]),
        ("no_pair", [r for r in rows if r["city"] not in ("武汉", "宜昌")]),
    ):
        out[part] = {
            "eligible": compare(seq),
            "scored": compare([r for r in seq if r["scored"]]),
            "cross": compare([r for r in seq if "D" in r["actions"]]),
        }
    return out


def passes(q, scores, external):
    if external and not all(
        r["split"] and r["direct"] > max(0, r["small"]) for r in q["outside"].values()
    ):
        return False
    if not all(
        scores["P"]["hits"] > scores[a]["hits"]
        and scores["P"]["mae_pp"] <= scores[a]["mae_pp"]
        for a in "AD"
    ):
        return False
    m, y = (q["outside"]["cross"]["sides"][e]["net"] for e in "MY")
    return m > 0 and y < 0
