"""Use the published first half of earlier cohorts without reading terminal outcomes."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def halftime(ticks, h):
    if len(ticks) != 3:
        raise ValueError("incomplete half path")
    nominal = h * (prod(ticks) - 1000**3) < 0
    adverse = h * (prod(2 * x + h for x in ticks) - 2000**3) < 0
    return nominal, adverse


def counts(archive, cal, m, day, start, donors, h):
    result = [[0] * 4, [0] * 4]
    for offset in range(start, start + 3):
        q = add_months(m, -offset)
        if q not in archive:
            continue
        old = archive[q]
        target = [add_months(q, j) for j in range(1, 4)]
        if target[-1] > m or max(cal[z][0] for z in target) > day:
            raise ValueError("unpublished half path")
        groups = set()
        for k in donors:
            side, rank = old[k]
            if side != h or rank is None:
                continue
            group = int(rank != 0)
            groups.add(group)
            nominal, adverse = halftime([cal[z][1][k] for z in target], h)
            line = result[group]
            line[1] += 1
            line[2] += nominal
            line[3] += adverse
        for group in groups:
            result[group][0] += 1
    return result


def decide(current, previous):
    def trigger(pair, column, mode):
        weak, other = pair
        if weak[0] < 2 or 2 * weak[column] <= weak[1]:
            return False
        return mode == "any" or (
            other[0] >= 2 and (2 * other[column] > other[1]) == (mode == "both")
        )

    choices = (
        trigger(current, 3, "weak"),
        trigger(current, 3, "any"),
        trigger(current, 2, "weak"),
        trigger(current, 3, "both"),
        trigger(previous, 3, "weak"),
    )
    return "".join(a for a, on in zip("PABCD", choices, strict=True) if on)


def replay(g, cal, lag):
    groups = g["groups"]
    training = {"joint": groups["market16"], "market16": groups["donors"]}
    if any(set(groups[k]) & set(v) for k, v in training.items()):
        raise ValueError("overlapping donor cities")
    archive: dict[date, dict] = {}
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        day = date.fromisoformat(w["issued_on"])
        cells = {}
        states = {}
        for k, c in w["cities"].items():
            flags = ""
            if c["quartile"] == 0 and c["risk"]:
                pool = "joint" if k in groups["joint"] else "market16"
                h = c["forecast_sign"]["J"]
                name = f"{pool}:{h}"
                if name not in states:
                    states[name] = [
                        counts(archive, cal, m, day, start, training[pool], h)
                        for start in (3, 6)
                    ]
                flags = decide(*states[name])
            cells[k] = {
                **update(c, flags),
                "quartile": c["quartile"],
                "risk": c["risk"],
            }
        tape.append({**w, "cities": cells, "halftime": states})
        if w["breadth"]:
            origin = date.fromisoformat(w["origin"]).replace(day=1)
            archive[origin] = {
                k: (c["forecast_sign"]["J"], c["quartile"]) for k, c in cells.items()
            }
    return tape


def batches(seq, members):
    table = {}
    for h in (1, -1):
        counts: Counter = Counter()
        expected = 0.0
        for w in seq:
            rows = [w["cities"][k] for k in members]
            active = [
                c
                for c in rows
                if c["quartile"] == 0 and c["risk"] and c["forecast_sign"]["J"] == h
            ]
            if not active:
                continue
            counts["months"] += 1
            counts["rows"] += len(active)
            expected += sum(c["risk"]["D"] for c in active)
            counts["wrong"] += sum(c["observed_sign"] == -h for c in active)
            gain = sum(-h * c["observed_sign"] for c in active)
            counts["ceiling"] += max(0, gain)
            if "A" in active[0]["flags"]:
                counts["after_A"] += max(0, gain)
                counts["A_months"] += 1
            if "P" in active[0]["flags"]:
                counts["net"] += gain
        table[str(h)] = {**counts, "expected": expected}
    return table


def audit(seq, members, mapping):
    events = []
    by_region: dict[str, int] = defaultdict(int)
    for w in seq:
        for k in members:
            c = w["cities"][k]
            if "P" in c["flags"]:
                h = c["forecast_sign"]["J"]
                gain = -h * c["observed_sign"]
                events.append([w["origin"], k, h, gain])
                by_region[mapping[k]] += gain
    net = sum(by_region.values())
    return {
        "net": net,
        "drop_province": net - max([0, *by_region.values()]),
        "events": events,
        "all": batches(seq, members),
        "recent": batches(seq[-70:], members),
    }
