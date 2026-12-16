"""Fixed urban roster versus monthly slots and whole-city label permutations."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import comb

from .city_resale_centres import ROSTER
from .city_resale_depositcurve import rates
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def plan(inside, strict):
    if strict:
        return "PB" if inside else "BC"
    return "D" if inside else ""


def replay(g, cal, records, lag, prior):
    if len(ROSTER) != 34 or not ROSTER <= set(
        g["groups"]["joint"] + g["groups"]["market16"]
    ):
        raise ValueError("unexpected historical roster")
    tape = []
    run = None
    for w in g["windows"]:
        history(cal, w, lag)
        t = w["origin"]
        curve = rates(records, w["issued_on"])
        one, three, five = curve["changes"]
        strict = five < min(one, three, 0)
        run = (run or t) if strict else None
        rows = {}
        if t[:7] >= "2013-05":
            for k, r in prior.get(t, {}).items():
                if (
                    strict != ("D" in r["actions"])
                    or r["parent"] != (five < min(0, one))
                    or curve["to"] != r["deposit"]
                ):
                    raise ValueError("different rate regime")
                if r["parent"] and (a := plan(k in ROSTER, strict)):
                    rows[k] = {"actions": a, "deposit": r["deposit"], "run": run}
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def probability(values, n, actual):
    """Count all size-n city subsets, not independent city-month selections."""
    ways = [Counter() for _ in range(n + 1)]
    ways[0][0] = 1
    for i, v in enumerate(values):
        for j in range(min(i + 1, n), 0, -1):
            for total, count in ways[j - 1].items():
                ways[j][total + v] += count
    total = comb(len(values), n)
    if sum(ways[n].values()) != total:
        raise ValueError("incomplete permutation support")
    return [sum(count for v, count in ways[n].items() if v >= actual), total]


def slots(rows):
    n = sum("P" in r["actions"] for r in rows)
    random = Fraction(n * sum(r["net"] for r in rows), len(rows))
    amounts = defaultdict(list)
    for r in rows:
        amounts[r["size"]].append(r["net"])
    small = Fraction()
    for a in sorted(amounts):
        v = amounts[a]
        take = min(n, len(v))
        small += Fraction(take * sum(v), len(v))
        n -= take
    return random, small


def audit(g, keys, ledger):
    by = defaultdict(list)
    totals = Counter()
    first = {}
    runs = Counter()
    sizes = {
        (w["origin"], k): abs(c["forecast_pct"]["A"])
        for w in g["windows"]
        for k, c in w["cities"].items()
    }
    for r in sorted(ledger, key=lambda v: v["origin"]):
        if "B" in r["actions"]:
            by[r["origin"]].append(dict(r, size=sizes[r["origin"], r["city"]]))
            totals[r["city"]] += r["net"]
        if "P" in r["actions"]:
            first.setdefault((r["run"], r["city"]), r["net"])
            runs[r["run"]] += r["net"]
    actual = sum(runs.values())
    n = len(ROSTER.intersection(keys))
    fractions = [slots(rows) for rows in by.values()]
    after = [r for r in ledger if "D" in r["actions"] and r["origin"][:7] >= "2019-10"]
    return {
        "runs": dict(runs),
        "first": {"n": len(first), "net": sum(first.values())},
        "without2015": sum(
            r["net"]
            for r in ledger
            if "P" in r["actions"] and r["origin"][:4] != "2015"
        ),
        "placebo": {"n": len(after), "net": sum(r["net"] for r in after)},
        "mixed": sum(
            0 < sum("P" in r["actions"] for r in seq) < len(seq) for seq in by.values()
        ),
        "random": float(sum(q[0] for q in fractions)),
        "small": float(sum(q[1] for q in fractions)),
        "actual": actual,
        "n_roster": n,
        "permutation": probability([totals[k] for k in keys], n, actual),
    }


def passes(q, scores, name):
    if name in ("donors", "market16"):
        top, total = q["permutation"]
        if 20 * top > total or q["actual"] <= max(q["random"], q["small"]):
            return False
    if name in ("primary", "other48", "market16"):
        return (
            q["without2015"] > 0
            and q["placebo"]["net"] > 0
            and all(
                scores["P"]["hits"] > scores[a]["hits"]
                and scores["P"]["mae_pp"] <= scores[a]["mae_pp"]
                for a in "BC"
            )
        )
    return True
