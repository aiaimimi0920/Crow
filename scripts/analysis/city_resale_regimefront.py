"""Transfer only matured disagreements among peers with the same latent direction."""

from collections import Counter
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_lagfront import fit, take
from .city_resale_yearmean import update

POOLS = {"joint": "market16", "market16": "joint"}


def slow(c):
    if c["regime"] is None:
        return 0
    p = c["regime"][0]
    return int(p > 2 / 3 + 1e-12) - int(1 - p > 2 / 3 + 1e-12)


def shares(cities, groups):
    totals: Counter = Counter()
    dissent: Counter = Counter()
    for pool in POOLS:
        for k in groups[pool]:
            c = cities[k]
            h = slow(c)
            if h:
                totals[pool, h] += 1
                dissent[pool, h] += int(c["forecast_sign"]["J"] == -h)
    rows = {}
    for pool, other in POOLS.items():
        for k in groups[pool]:
            c = cities[k]
            h = slow(c)
            own, away = totals[pool, h] - 1, totals[other, h]
            if h and c["forecast_sign"]["J"] == h and min(own, away) >= 3:
                rows[k] = [dissent[pool, h], own, dissent[other, h], away]
    return rows


def point(r):
    # fit takes increasing first and decreasing second coordinate.
    return Fraction(r[0], r[1]), -Fraction(r[2], r[3])


def flags(row, rule, directional):
    if row is None:
        return ""
    xy = point(row)
    own, away = 2 * row[0] > row[1], 2 * row[2] > row[3]
    yes = take(rule, xy), own and away, away, own, take(directional, xy)
    return "".join(a for a, ok in zip("PABCD", yes, strict=True) if ok)


def learn(w, used, groups, cal, m, at):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    months = [add_months(t, j) for j in range(1, 7)]
    if months[-1] >= m:
        return False
    if any(str(cal[q][0]) >= at for q in months):
        raise ValueError("unreleased outcome")
    for pool in POOLS:
        for k in groups[pool]:
            c = w["cities"][k]
            if not c["votes"]:
                continue
            value = prod(cal[q][1][k] for q in months)
            truth = (value > 10**18) - (value < 10**18)
            if truth != c["observed_sign"]:
                raise ValueError("training label mismatch")
            j = c["forecast_sign"]["J"]
            for side in (0, j):
                used[pool, side][point(c["votes"])] -= j * truth
    return True


def boundary(counts):
    if not counts:
        return []
    # Coordinate ranks preserve the product order and avoid a dense Fraction grid.
    xs, ys = [sorted({p[i] for p in counts}) for i in (0, 1)]
    a, b = [{x: i for i, x in enumerate(axis)} for axis in (xs, ys)]
    front, _ = fit({(a[x], b[y]): v for (x, y), v in counts.items()})
    return [(xs[i], ys[j]) for i, j in front]


def replay(g, cal, lag):
    groups = g["groups"]
    pools = {k: p for p in POOLS for k in groups[p]}
    tape: list[dict] = []
    used: dict[tuple[str, int], Counter] = {
        (k, h): Counter() for k in POOLS for h in (-1, 0, 1)
    }
    cursor = 19
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        while cursor < i and learn(tape[cursor], used, groups, cal, m, w["issued_on"]):
            cursor += 1
        models = {k: boundary(v) for k, v in used.items()}
        rows = shares(w["cities"], groups) if i >= 19 else {}
        cells = {}
        for k, c in w["cities"].items():
            other = POOLS[pools[k]]
            h = c["forecast_sign"]["J"]
            r = rows.get(k)
            tag = flags(r, models[other, 0], models[other, h])
            cells[k] = {**update(c, tag), "votes": r}
        plan = {
            "through": tape[cursor - 1]["origin"] if cursor > 19 else None,
            "frontiers": {
                f"{pool}:{h}": [[str(x), str(-y)] for x, y in front]
                for (pool, h), front in models.items()
            },
        }
        tape.append({**w, "plans": plan, "cities": cells})
    return tape


def maximum(rows):
    rules = {}
    for sign in (-1, 1):
        counts: Counter = Counter()
        for year, j, q, net in rows:
            if j == sign:
                counts[q] += net
        rules[sign] = boundary(counts)
    years: Counter = Counter()
    for year, j, q, net in rows:
        if take(rules[j], q):
            years[year] += net
    return years


def audit(seq, members):
    rows = []
    actions = {}
    for w in seq:
        y = w["origin"][:4]
        events = []
        for k in members:
            c = w["cities"][k]
            if c["votes"] is None:
                continue
            j = c["forecast_sign"]["J"]
            gain = -j * c["observed_sign"]
            rows.append((y, j, point(c["votes"]), gain))
            if "A" in c["flags"]:
                events.append(gain)
        if events:
            actions[w["origin"]] = [len(events), sum(events)]
    years = maximum(rows)
    calendar = {w["origin"][:4] for w in seq}
    omitted = sorted(calendar, key=lambda y: (-years[y], y))[:2]
    kept = maximum([r for r in rows if r[0] not in omitted])
    return {
        "n": len(rows),
        "gained": sum(v > 0 for *_, v in rows),
        "lost": sum(v < 0 for *_, v in rows),
        "best": sum(years.values()),
        "omitted": omitted,
        "after": sum(kept.values()),
        "majorities": actions,
    }
