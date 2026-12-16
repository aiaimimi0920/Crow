"""Limit a funding intervention by published local calls; audit market errors separately."""

from collections import Counter, defaultdict
from itertools import groupby

from . import city_resale_flowkernel as flow
from . import city_resale_fundrotation as prior
from .city_direction import direction
from .city_fold_harness import project

ARMS = prior.ARMS
PAIRS = (*prior.PAIRS, "Y-A")


def take(candidates, limit):
    kept = set()
    for _, block in groupby(sorted(candidates), key=lambda x: x[0]):
        keys = {k for _, k in block}
        if len(kept) + len(keys) > limit:
            break
        kept.update(keys)
    return kept


def allocate(inputs, vote):
    """Inputs contain only A, U, prior A and current published ticks."""
    gap = 0
    eligible = {}
    local = set()
    for k, (a, u, old, ticks) in inputs.items():
        if direction(a) * direction(u) < 0:
            gap += direction(u)
            local.add(k)
        if old * a < 0 and any((x - 1000) * old > 0 for x in ticks):
            eligible[k] = direction(old) * min(abs(a), abs(old))
    pool = [(abs(inputs[k][0]), k) for k, v in eligible.items() if v * gap > 0]
    h = take([x for x in pool if x[1] in local], abs(gap))
    r = take(pool, abs(gap))
    out = {}
    for k, (a, _, _, _) in inputs.items():
        v = eligible.get(k, 0)
        funded = vote * v > 0
        out[k] = {
            "B": v if funded and k in h else a,
            "Y": v if funded else a,
            "H": v if k in h else a,
            "P": v if funded and k in local else a,
            "R": v if funded and k in r else a,
        }
    return out, eligible


def replay(windows, clock, book, ids, train):
    rows = prior.replay(windows, clock, book, ids, train)
    last = {}
    for w in rows:
        cells = w["cities"]
        vote = next(iter(cells.values()))["votes"]["B"]
        inputs = {
            k: (
                c["forecast_pct"]["A"],
                c["forecast_pct"]["U"],
                last.get(k, 0),
                c["ticks"],
            )
            for k, c in cells.items()
        }
        decisions, eligible = allocate(inputs, vote)
        for k, c in cells.items():
            f = c["forecast_pct"]
            if decisions[k]["Y"] != f["B"]:
                raise ValueError("unmatched rotation control")
            last[k] = f["A"]
            cells[k] = {
                **project(c, {**f, **decisions[k]}),
                "eligible": direction(eligible.get(k, 0)),
            }
    return rows


def diagnose(cells):
    """Ex-post counts only. No diagnostic value is ever used to set a forecast."""
    head = next(iter(cells.values()))
    vote = head["votes"]["B"]
    y = {k: c["observed_sign"] for k, c in cells.items()}
    f = {k: c["forecast_sign"] for k, c in cells.items()}
    errors = {k: y[k] if s["A"] * y[k] < 0 else 0 for k, s in f.items()}
    net = sum(errors.values())
    common = [k for k, s in f.items() if s["A"] and s["U"] and y[k]]
    report = {
        "clock": [head["issued"], head["year_end"], vote],
        "truth": y,
        "score": direction(net) * vote,
        "weighted": net * vote,
    }
    for arm in "AU":
        diff = sum(y[k] - f[k][arm] for k in common)
        report[arm] = direction(diff) * vote
    stats = Counter()
    if vote:
        for k, c in cells.items():
            side = c["eligible"]
            if not side:
                continue
            gain = side * y[k]
            for label, on in (
                ("acted", side == vote),
                ("oracle", net * side > 0),
                ("others", (net - errors[k]) * side > 0),
                ("confirmed", side == vote and net * side > 0),
            ):
                if on:
                    stats[label] += 1
                    stats[label + "_net"] += gain
    report["effects"] = dict(stats)
    return report


def audit(rows):
    out = flow.audit(rows)
    actions = []
    gains = Counter()
    months = {}
    split = defaultdict(Counter)
    for w in rows:
        t, cells = w["origin"], w["cities"]
        head = next(iter(cells.values()))
        if "eligible" not in head:
            continue
        m = head["year_end"]
        line = diagnose(cells)
        months[m] = line
        if line["clock"][2]:
            effects = line["effects"]
            key = {-1: "wrong", 0: "tie", 1: "right"}[line["score"]]
            for tag in ("all", key, "action" if effects.get("acted") else "silent"):
                split[tag].update(effects)
                split[tag].update(
                    months=1, **{a: line[a] for a in ("score", "weighted", "A", "U")}
                )
        for k, c in cells.items():
            f = c["forecast_sign"]
            if f["B"] != f["A"]:
                gain = f["B"] * c["observed_sign"]
                actions.append([head["issued"], k, m, m, gain, f["B"]])
                gains[t] += gain
    out["funds"] = {
        "months": months,
        "actions": actions,
        "split": dict(split),
        "drop_month": sum(gains.values()) - max([0, *gains.values()]),
    }
    return out


def contrast(left, right, same):
    if left.keys() != right.keys() or len(left) != 156:
        raise ValueError("misaligned windows")
    counts = Counter()
    for m, a in left.items():
        b = right[m]
        if a["clock"] != b["clock"]:
            raise ValueError("different alert timing")
        if same and a["truth"] != b["truth"]:
            raise ValueError("different city outcomes")
        if not same and a["truth"].keys() & b["truth"].keys():
            raise ValueError("overlapping transfer cities")
        if a["clock"][2]:
            x, y = a["score"], b["score"]
            counts["difference"] += y - x
            if x and y:
                counts.update(both=1, left=x, right=y)
            else:
                counts["unpaired"] += y - x
    return counts


def extra_checks(stats, transfer, checks):
    flow.extra_checks(stats, transfer, checks)
    main, simple, extra = [
        g["all"] for g in (stats["joint"], transfer["market52"], transfer["market16"])
    ]
    for name, z in (("main", main), ("extra", extra)):
        checks.pop(name + "_static")
        f = z["audit"]["funds"]
        checks[name + "_without_month"] = f["drop_month"] > 0
        checks[name + "_controls"] = (
            min(z["pairs"]["B-" + a]["net"] for a in "CYPHR") > 0
        )
        if f["split"]["all"].get("acted_net", 0) != z["pairs"]["Y-A"]["net"]:
            raise ValueError("unmatched intervention effects")
    a, b, c = [z["audit"]["funds"]["months"] for z in (main, simple, extra)]
    return {"model_change": contrast(a, b, True), "panel_change": contrast(b, c, False)}
