"""A within-quarter reversal against still-accelerating quarterly prices."""

from collections import Counter

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_quartileturn import GROUPS, cuts, quarters
from .city_resale_votetwin import CLOCK


def features(values, h, stress):
    p = h if stress else 0
    old, new = quarters(values, -p)
    a, b, last = values[-3:]
    first = (2 * a - p) * (2 * b - p)
    end = (2 * last + p) ** 2
    return h * old, h * new, h * first, h * end


def wave(rows):
    x, y, early, last = map(cuts, zip(*rows, strict=True))
    speeds = sum(b > a for a, b, _, _ in rows)
    brakes = sum(d < c for _, _, c, d in rows)
    return {
        "quarter": y[1] > 0
        and all(b > a for a, b in zip(x, y, strict=True))
        and speeds * 2 > len(rows),
        "month": all(b < a for a, b in zip(early, last, strict=True))
        and brakes * 2 > len(rows),
        "speeds": speeds,
        "brakes": brakes,
    }


def actions(row, signal):
    x, y, early, last = row
    if early <= last:
        return ""
    local = y > max(x, 0)
    return "".join(
        a
        for a, flag in (
            ("P", signal["month"] and signal["quarter"] and local),
            ("B", signal["month"] and signal["quarter"]),
            ("C", signal["month"]),
            ("D", local),
        )
        if flag
    )


def decide(groups, ticks, signs, stress, alternate):
    moves, waves = {}, {}
    for h in (1, -1):
        data = {k: features(v, h, stress) for k, v in ticks.items()}
        for tag in GROUPS:
            use16 = tag == "other48" or (tag == "primary" and alternate)
            source = groups["market16" if use16 else "other48"]
            if not data.keys() >= set(source + groups[tag]):
                continue
            signal = wave([data[k] for k in source])
            waves.setdefault(tag, {})[str(h)] = signal
            for k in groups[tag]:
                if signs.get(k) == h and (flags := actions(data[k], signal)):
                    moves[k] = {"actions": flags}
    return moves, waves


def replay(g, cal, lag, parent, stress=False, alternate=False):
    groups = g["groups"]
    keys = set().union(*(groups[tag] for tag in GROUPS))
    if len(keys) != 68 or any(groups[k] != parent["groups"][k] for k in GROUPS):
        raise ValueError("unmatched groups")
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, j) for j in range(-5, 1)]
        if any(d in cal and str(cal[d][0]) > w["issued_on"] for d in dates):
            raise ValueError("unpublished price")
        ticks = {
            k: [cal[d][1][k] for d in dates]
            for k in keys
            if all(d in cal and k in cal[d][1] for d in dates)
        }
        signs = {k: c["forecast_sign"]["A"] for k, c in w["cities"].items()}
        rows, waves = decide(groups, ticks, signs, stress, alternate)
        if waves.keys() != parent["waves"][w["origin"]].keys():
            raise ValueError("different coverage")
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "waves": waves,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def contrast(prior, current):
    def selected(z):
        return {
            (r["city"], r["origin"]): r["net"]
            for r in z["ledger"]
            if "P" in r["actions"]
        }

    left, right = selected(prior), selected(current)
    new = right.keys() - left.keys()
    return {
        "common": len(left.keys() & right.keys()),
        "saved_new": sum(right[k] > 0 for k in new),
        "spoiled_new": sum(right[k] < 0 for k in new),
    }


def align(panel, results, tag):
    editions = {}
    for stage, g in panel.items():
        months = {w["origin"]: w["reference_month"] for w in g["windows"]}
        for r in results[stage]["audit"][tag]["ledger"]:
            if "P" not in r["actions"]:
                continue
            key = (months[r["origin"]], r["city"])
            pair = editions.setdefault(key, {})
            if stage in pair:
                raise ValueError("duplicate issue for reference month")
            pair[stage] = r["net"]
    counts = Counter()
    for pair in editions.values():
        if len(pair) == 1:
            counts["single"] += 1
            counts["single_saved"] += int(1 in pair.values())
        else:
            labels = {2: "both_saved", -2: "both_wrong", 0: "opposed"}
            counts[
                labels[sum(pair.values())] if 0 not in pair.values() else "flat"
            ] += 1
    return {"unique": len(editions), **counts}
