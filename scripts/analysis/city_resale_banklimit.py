"""Learn alert cutoffs on settled out-of-group outcomes. Bound scores only afterwards."""

from collections import Counter
from datetime import date
from math import fsum, lcm

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_pathbound import partition
from .city_resale_votetwin import CLOCK

GROUPS = ("primary", "other48", "market16")
UNIT = lcm(*range(1, 13))


def shares(row):
    d, b, weak, _ = row["counts"]
    n = row["n"]
    if not 1 <= n <= 12 or not 0 <= d <= min(b, weak) or max(b, weak) > n:
        raise ValueError("invalid ballot counts")
    return {
        a: v * (UNIT // n) for a, v in zip("PBCD", (b - d, b, n - weak, d), strict=True)
    }


def fit(records, arm):
    best = (0, 0, 0)
    by_year = Counter()
    changes = []
    total = 0
    levels = {}
    for r in records:
        if r[arm] > 0:
            levels.setdefault(r[arm], []).append(r)
    for cut in sorted(levels, reverse=True):
        for r in levels[cut]:
            by_year[r["year"]] += r["net"]
            total += r["net"]
            changes.append(r["delta"])
        worst = total - max(by_year.values())
        if worst > 0 and fsum(changes) <= 0:
            best = max(best, (worst, total, cut))
    return best[2] or None


def settled(cal, t, reference, issue):
    months = [add_months(t, j) for j in range(1, 7)]
    return months[-1] < reference and all(cal[m][0] < issue for m in months)


def train(cal, reference, issue, past, owner):
    rows = []
    for w, features in past:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        if not settled(cal, t, reference, issue):
            continue
        for k, r in features.items():
            source = owner[k]
            if source == "primary":
                continue
            c = w["cities"][k]
            f = c["forecast_pct"]["A"]
            y = c["observed_pct"]
            rows.append(
                {
                    **r,
                    "group": source,
                    "year": t.year,
                    "net": -c["observed_sign"],
                    "delta": abs(y + f / 2) - abs(y - f),
                }
            )
    return {key: thresholds([r for r in rows if r["group"] != key]) for key in GROUPS}


def thresholds(pool):
    return {"n": len(pool), "cuts": {a: fit(pool, a) for a in "PBCD"}}


def replay(g, cal, lag, ballots):
    owner = {k: name for name in GROUPS for k in g["groups"][name]}
    if len(owner) != 68:
        raise ValueError("unmatched groups")
    tape = []
    past = []
    for w in g["windows"]:
        ref = history(cal, w, lag)[-1]
        scores = {k: shares(v) for k, v in ballots.get(w["origin"], {}).items()}
        models = (
            train(cal, ref, date.fromisoformat(w["issued_on"]), past, owner)
            if scores
            else {}
        )
        rows = {}
        for k, s in scores.items():
            if w["cities"][k]["forecast_sign"]["A"] != 1:
                raise ValueError("not a bullish row")
            cuts = models[owner[k]]["cuts"]
            flags = "".join(a for a, v in cuts.items() if v is not None and s[a] >= v)
            rows[k] = {"actions": flags, "points": s}
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "models": models,
            }
        )
        if scores:
            past.append((w, scores))
    return tape


def hindsight(rows, gain):
    points = [{**r["points"], "net": r[gain]} for r in rows]
    single = {}
    for a in "PBCD":
        levels = Counter()
        for r in points:
            levels[r[a]] += r["net"]
        running = 0
        best = 0
        for cut in sorted(levels, reverse=True):
            running += levels[cut]
            best = max(best, running)
        single[a] = {
            "max_net": best,
            "majority": sum(v for k, v in levels.items() if k * 2 > UNIT),
        }
    return {
        "single": single,
        "joint": {a: partition(points, tuple(a), ()) for a in ("PD", "PC")},
    }
