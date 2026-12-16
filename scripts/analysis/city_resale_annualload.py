"""A December-only release clock and finite annual assignment diagnostics."""

from collections import Counter, defaultdict
from datetime import date
from itertools import combinations
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def annual(rows, origin, issued):
    month = max(
        (
            m
            for m, r in rows.items()
            if m.endswith("-12") and r["public_by_day"] < issued
        ),
        default=None,
    )
    if not month:
        return None
    t = date.fromisoformat(origin)
    age = 12 * (t.year - int(month[:4])) + t.month - 12
    if not 1 <= age <= 13 or rows[month]["gap"] is None:
        return None
    return {"report": month, "age": age, "positive": rows[month]["gap"] > 1}


def actions(q, original):
    if not q:
        if original:
            raise ValueError("prior December decision outside annual clock")
        return ""
    if original and not q["positive"]:
        raise ValueError("different annual vote")
    if not q["positive"]:
        return "B"
    return ("PAB" if original else "PB") + ("C" if q["age"] <= 6 else "D")


def replay(g, cal, lag, rows):
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        q = annual(rows, w["origin"], w["issued_on"])
        cells = {}
        for k, c in w["cities"].items():
            on = c["broad_stall"]
            flags = actions(q, "C" in c["flags"]) if on else ""
            cells[k] = {
                **update(c, flags),
                "broad_stall": on,
                "support_key": c["support_key"],
            }
        tape.append({**w, "cities": cells, "annual": q})
    return tape


def stress(seq, members, cal):
    seen = set()
    counts: Counter = Counter()
    contribution: Counter = Counter()
    ledger = []
    for w in seq:
        for k in members:
            c = w["cities"][k]
            if "P" not in c["flags"]:
                continue
            report = w["annual"]["report"]
            gain = -c["observed_sign"]
            t = date.fromisoformat(w["origin"]).replace(day=1)
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            if abs((prod(ticks) - 1000**6) / 10**16 - c["observed_pct"]) > 1e-7:
                raise ValueError("different target path")
            upper = prod(2 * x + 1 for x in ticks) - 2000**6
            adverse = int(upper < 0) - int(upper > 0)
            counts.update(net=gain, adverse=adverse)
            contribution[report] += gain
            if (k, report) not in seen:
                seen.add((k, report))
                counts.update(first=gain, first_n=1)
            if "A" not in c["flags"]:
                counts.update(extra=gain, extra_n=1)
            ledger.append([w["reference_month"], k, report, gain, adverse])
    return {
        "counts": counts,
        "reports": contribution,
        "drop": counts["net"] - max([0, *contribution.values()]),
        "ledger": ledger,
    }


def summarize(rows, selected):
    years: Counter = Counter()
    recent = 0
    for r, year, late, gain in rows:
        if r in selected:
            years[year] += gain
            if late:
                recent += gain
    return [years.total(), recent, sum(sorted([0, 0, *years.values()])[:-2])]


def assignments(tape, groups):
    votes = {}
    pools = defaultdict(list)
    for i, w in enumerate(tape):
        q = w["annual"]
        if not q:
            continue
        for key, members in groups.items():
            cells = [w["cities"][k] for k in members if w["cities"][k]["broad_stall"]]
            if not cells:
                continue
            r = q["report"]
            votes[r] = q["positive"]
            gain = -sum(c["observed_sign"] for c in cells)
            pools[key].append((r, w["origin"][:4], i >= len(tape) - 70, gain))
    chosen = sorted(k for k, yes in votes.items() if yes)
    ref = {k: summarize(pools[k], chosen) for k in groups}
    counts: Counter = Counter()
    for subset in combinations(sorted(votes), len(chosen)):
        values = {k: summarize(pools[k], subset) for k in groups}
        good = [k for k in groups if values[k][0] >= ref[k][0]]
        counts.update(good)
        counts.update(
            total=1,
            together=int(len(good) == len(groups)),
            robust=int(all(a > 0 and b >= 0 and c > 0 for a, b, c in values.values())),
        )
    return {"votes": votes, "reference": ref, "counts": counts}
