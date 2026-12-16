"""Can a relative transaction signal actually separate rising from falling cities?"""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from statistics import mean

from . import city_resale_dualorigin as union
from . import city_resale_mixhorizon as prior
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
extra_checks = prior.extra_checks
RULES = {
    "B": ("mix", "price"),
    "C": ("mix",),
    "Y": ("price",),
    "P": ("resale", "price"),
}


def matching(values, sides, metrics):
    edges = [
        (a, b)
        for a in values
        for b in values
        if sides[a] < 0 < sides[b]
        and all(prior.order(values[a][m], values[b][m]) > 0 for m in metrics)
    ]
    degree = Counter(k for edge in edges for k in edge)
    return {a: b for a, b in edges if degree[a] == degree[b] == 1}


def replay(windows, clock, book, ids, train):
    data, (base, inputs) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        values = prior.panel(inputs, base[0], clock[t])
        sides = {k: c["forecast_sign"]["B"] for k, c in w["cities"].items()}
        changes = defaultdict(set)
        for arm, metrics in RULES.items():
            for a, b in matching(values, sides, metrics).items():
                changes[a].add(arm)
                changes[b].add(arm)
                if arm == "B":
                    changes[a].add("H")
                    changes[b].add("R")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["B"])
            p.update(N=f["N"], D=f["D"])
            p.update({arm: -f["B"] / 2 for arm in changes[k]})
            cells[k] = {**project(c, p), "activity": values.get(k)}
        out.append({"origin": t, "cities": cells})
    return out


def summarize_pairs(events):
    months = defaultdict(list)
    cities = defaultdict(lambda: defaultdict(list))
    for t, i, j, winner, vote in events:
        months[t].append(vote)
        cities[i, j][winner].append(vote)
    balanced = [
        mean(mean(group) for group in sides.values())
        for sides in cities.values()
        if len(sides) == 2
    ]
    rates = [mean(v) for v in months.values()]
    return {
        "n": len(events),
        "months": len(months),
        "net": sum(v for *_, v in events),
        "score": mean(rates) if rates else None,
        "balanced_pairs": len(balanced),
        "balanced": mean(balanced) if balanced else None,
    }


def rank_test(rows):
    parts = defaultdict(list)
    for w in rows:
        cells = w["cities"]
        for i, j in combinations(
            sorted(k for k, c in cells.items() if c.get("activity")), 2
        ):
            a, b = cells[i], cells[j]
            delta = a["observed_pct"] - b["observed_pct"]
            if delta == 0:
                continue
            votes = {
                m: prior.order(a["activity"][m], b["activity"][m])
                for m in prior.METRICS
            }
            actual = (a["observed_sign"], b["observed_sign"])
            sides = (a["forecast_sign"]["A"], b["forecast_sign"]["A"])
            tags = ["all"]
            if actual[0] * actual[1] < 0:
                tags.append("split")
                if sides == (-1, -1):
                    tags.append("miss")
                if sides[0] * sides[1] < 0:
                    tags.append("trade")
            elif actual[0] == actual[1] != 0:
                tags.append("up" if actual[0] > 0 else "down")
            for m, side in votes.items():
                if not side:
                    continue
                event = (
                    w["origin"],
                    i,
                    j,
                    i if delta > 0 else j,
                    1 if side * delta > 0 else -1,
                )
                for tag in tags:
                    parts[tag + "_" + m].append(event)
                    if all(votes.values()):
                        parts[tag + "_common_" + m].append(event)
    out = {k: summarize_pairs(v) for k, v in parts.items()}
    cases = parts["split_mix"]
    for index, keys in (
        ("city", {u for v in cases for u in v[1:3]}),
        ("month", {v[0] for v in cases}),
    ):
        out["drop_" + index] = {
            k: summarize_pairs(
                [v for v in cases if k not in (v[1:3] if index == "city" else (v[0],))]
            )["score"]
            for k in sorted(keys)
        }
    return out


def review(rows, drop):
    chosen = []
    events = []
    nets = []
    years = Counter()
    expected = Fraction()
    for w in rows:
        t = w["origin"]
        changed = []
        for side in (-1, 1):
            pool = []
            n = 0
            for k, c in w["cities"].items():
                f = c["forecast_sign"]
                if k in drop or not c.get("activity") or f["A"] != side:
                    continue
                pool.append(-side * c["observed_sign"])
                if f["B"] != side:
                    changed.append(c)
                    events.append([t, k, side, c["observed_sign"]])
                    n += 1
            if pool:
                expected += Fraction(n * sum(pool), len(pool))
        nets.append(paired(changed, "B", "A")["net"])
        years[t[:4]] += nets[-1]
        chosen.extend(changed)
    return {
        "events": events,
        "chosen": paired(chosen, "B", "A"),
        "expected": str(expected),
        "without_two": sum(sorted(years.values())[:-2]),
        "without_half": sum(nets)
        - max([0] + [sum(nets[i : i + 6]) for i in range(len(rows) - 5)]),
    }


def audit(rows):
    return {
        **yearly.audit(rows),
        "rank": rank_test(rows),
        "screen": {
            "all": review(rows, set()),
            "outside": review(rows, {"北京", "深圳"}),
        },
    }


def verify(result):
    for name, z in (
        ("joint", result["results"]["joint"]),
        ("market16", result["transfer"]["market16"]),
    ):
        rank = z["all"]["audit"]["rank"]
        q = rank.get("split_mix", {})
        result["checks"][name + "_distinguish"] = all(
            v is not None and v > 0
            for v in (
                q.get("score"),
                q.get("balanced"),
                *rank["drop_city"].values(),
                *rank["drop_month"].values(),
            )
        )
