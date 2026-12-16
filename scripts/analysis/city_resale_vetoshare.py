"""Attribute direction changes and test whether vetoes transfer across groups."""

from collections import defaultdict
from statistics import mean

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_resale_carryimpulse import impulse
from .city_resale_handoff import clocks
from .city_resale_robustgain import align

PAIRS = ("J-N", "B-N", "B-J", "H-J", "P-J", "R-J")


def changes(signs, first, old, votes):
    if first:
        n = signs["N"]
        price = old and old["A"] != old["N"] and old["A"] * n == -1
        fund = (
            old and old["first"] * n == -1 and votes and all(v == -n for v in votes[:3])
        )
        cause = (
            "both" if fund and price else "fund" if fund else "price" if price else None
        )
        if signs["J"] != signs["A"] or (signs["A"] != n) != bool(cause):
            raise ValueError("different initial correction")
        return [(cause, "A", "N")] if cause else []
    if signs["D"] != signs["J"] or signs["L"] != signs["X"]:
        raise ValueError("unexpected level reversal")
    return [
        (key, a, b)
        for key, a, b in (("roll", "A", "N"), ("relay", "X", "A"), ("region", "D", "X"))
        if signs[a] != signs[b]
    ]


def share(pool, groups, donors):
    # pool only contains strict N switches into ONE direction.
    out = {}
    for k, held in pool.items():
        if held:
            continue
        peers = [
            v for j, v in pool.items() if groups[j] in donors and groups[j] != groups[k]
        ]
        yes, total = sum(peers), len(peers)
        out[k] = {
            "B": yes >= 2 and 2 * yes > total,
            "P": total >= 2 and not yes,
            "H": bool(yes),
            "R": True,
        }
    return out


def apply(w, raw, old, first, votes, groups, donors):
    cells = {}
    pools = {-1: {}, 1: {}}
    for k, c in w["cities"].items():
        a = raw["cities"][k]
        if c["forecast_pct"]["N"] != a["forecast_pct"]["N"]:
            raise ValueError("changed baseline")
        f = dict(c["forecast_pct"], A=a["forecast_pct"]["A"])
        f.update(dict.fromkeys("BHPR", f["J"]))
        s = {key: direction(v) for key, v in f.items()}
        previous = old.get(k)
        side = s["N"] if previous and previous["first"] * s["N"] == -1 else 0
        if side:
            pools[side][k] = s["J"] != side
        path = changes(s, first, previous, votes)
        cells[k] = {**project(c, f), "path": path, "switch": side}
    for pool in pools.values():
        for k, actions in share(pool, groups, donors).items():
            c = cells[k]
            f = c["forecast_pct"]
            cells[k] = project(
                c, {**f, **{key: -f["J"] / 2 for key, yes in actions.items() if yes}}
            )
    return {**w, "cities": cells}


def replay(panel, groups, donors, records):
    seq = {k: v[0] for k, v in panel.items()}
    align(seq["initial"], seq["revision"])
    for stage in seq:
        clocks(seq, stage)
    result = {s: [] for s in seq}
    prev = {}
    for i, w in enumerate(seq["initial"]):
        early, late = [panel[s][1][i] for s in ("initial", "revision")]
        current = {
            k: {"first": c["forecast_sign"]["N"]} for k, c in early["cities"].items()
        }
        votes, pair = impulse(records, w)
        if not pair or pair[1] != w["reference_month"]:
            votes = None
        for stage, raw, prior in (
            ("initial", early, prev),
            ("revision", late, current),
        ):
            row = seq[stage][i]
            if (
                any(
                    raw[key] != row[key]
                    for key in ("origin", "issued_on", "reference_month")
                )
                or row["cities"].keys() != groups.keys()
                or raw["cities"].keys() != groups.keys()
            ):
                raise ValueError("unmatched decision panel")
            result[stage].append(
                apply(row, raw, prior, stage == "initial", votes, groups, donors)
            )
        prev = {
            k: {**current[k], **c["forecast_sign"]} for k, c in late["cities"].items()
        }
    return result


def gain(c, a, b):
    return int(hit(c, a)) - int(hit(c, b))


def matched(rows, a, b):
    n = chosen = net = full = other = batches = partial = 0
    expected = 0.0
    for w in rows:
        pools = defaultdict(list)
        for c in w["cities"].values():
            side = c["switch"]
            if side and c["forecast_sign"][b] == side:
                pools[side].append(
                    (
                        c["forecast_sign"][a] != side,
                        int(c["observed_sign"] == -side)
                        - int(c["observed_sign"] == side),
                    )
                )
            else:
                other += gain(c, a, b)
        for group in pools.values():
            n += len(group)
            count = sum(take for take, _ in group)
            if not count:
                continue
            batches += 1
            chosen += count
            net += sum(v for take, v in group if take)
            expected += count * mean(v for _, v in group)
            if count == len(group):
                full += count
            else:
                partial += 1
    return {
        "pool": n,
        "chosen": chosen,
        "net": net,
        "expected": expected,
        "whole": full,
        "other_net": other,
        "batches": batches,
        "partial": partial,
    }


def spread(events):
    months = defaultdict(int)
    cities = set()
    for i, k, v in events:
        months[i] += v
        cities.add(k)
    net = sum(months.values())
    best = max(
        (
            sum(v for j, v in months.items() if i <= j < i + 12)
            for i in range(min(months) - 11, max(months) + 1)
        ),
        default=0,
    )
    return {
        "n": len(events),
        "cities": len(cities),
        "months": len(months),
        "net": net,
        "omit_year": net - max(0, best),
    }


def audit(rows):
    routes = defaultdict(list)
    combined = defaultdict(list)
    for i, w in enumerate(rows):
        for k, c in w["cities"].items():
            for key, a, b in c["path"]:
                routes[key].append((i, k, gain(c, a, b)))
            if c["path"]:
                combined["+".join(p[0] for p in c["path"])].append(
                    (i, k, gain(c, "J", "N"))
                )
            for pair in ("B-J", "B-N", "J-N"):
                a, b = pair.split("-")
                if c["forecast_sign"][a] != c["forecast_sign"][b]:
                    routes[pair].append((i, k, gain(c, a, b)))
    return {
        "steps": {k: spread(v) for k, v in routes.items()},
        "routes": {k: spread(v) for k, v in combined.items()},
        "matched": {p: matched(rows, *p.split("-")) for p in ("J-N", "B-J")},
    }


def quotes(seq):
    cells = defaultdict(list)
    for rows in seq.values():
        for w in rows:
            for k, c in w["cities"].items():
                if c["forecast_sign"]["J"] != c["forecast_sign"]["N"]:
                    cells[w["reference_month"], k].append(gain(c, "J", "N"))
    return {
        "unique": len(cells),
        "repeated": sum(len(v) > 1 for v in cells.values()),
        "net": sum(map(mean, cells.values())),
    }
