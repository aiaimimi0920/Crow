"""Compare a city's own matched-week demand change to the prior issue."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from itertools import combinations
from statistics import mean

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_spellnews as check
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_buyersplit import interval
from .city_resale_mixhorizon import order
from .city_resale_turncommon import collect
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
FIELDS = ("mix", "resale", "area")


def divide(a, b):
    return a[0] / b[1], a[1] / b[0]


def levels(weeks):
    resale, new = zip(*weeks.values(), strict=True)
    a, b = interval(resale), interval(new)
    area = Fraction(sum(r[0] for r in resale), len(resale))
    return {
        "mix": divide(a, b),
        "resale": a,
        "new": b,
        "area": (area - Fraction(1, 2), area + Fraction(1, 2)),
    }


def changes(now, old, vendor):
    delta = {field: divide(now[field], old[field]) for field in FIELDS}
    growth = now["resale"][0] > 1 and delta["resale"][0] > 1
    mix = delta["mix"][0] > 1
    both = growth and mix
    return {
        "delta": delta,
        "vendor": vendor,
        "rules": {
            "B": both,
            "C": growth,
            "Y": mix,
            "P": both and delta["area"][0] > 1,
            "H": both and now["new"][0] > 1,
            "R": both and now["new"][1] < 1,
        },
    }


def reason(now, old):
    if not old:
        return "missing"
    if now["vendor"] != old["vendor"]:
        return "vendor"
    if now["end"] - old["end"] < timedelta(days=28):
        return "overlap"
    return "paired"


def prepare(rows, anchors, prior):
    sources = {}
    values = {}
    for month, anchor in anchors.items():
        t = month + "-12"
        row = rows[anchor["code"]]
        if str(row["ready"]) != anchor["public"]:
            raise ValueError("unmatched anchor clock")
        data = collect(rows, row["code"], date.fromisoformat(t))
        valid = {k: v for k, v in data.items() if 0 in v and len(v) >= 3}
        values[t] = {k: levels(v) for k, v in valid.items()}
        if {k: (v["resale"], v["new"]) for k, v in values[t].items()} != prior[t]:
            raise ValueError("changed paired weeks")
        sources[t] = {
            "code": row["code"],
            "end": str(row["end"]),
            "vendor": row["vendor"],
            "public": str(row["ready"]),
            "weeks": {k: sorted(v) for k, v in valid.items()},
        }
    by = {}
    counts = Counter()
    for t, v in values.items():
        last = str(add_months(date.fromisoformat(t), -1))
        now = rows[sources[t]["code"]]
        old = rows[sources[last]["code"]] if last in sources else None
        by[t] = {}
        for k, level in v.items():
            tag = reason(now, old if k in values.get(last, {}) else None)
            counts[tag] += 1
            if tag == "paired":
                by[t][k] = changes(level, values[last][k], now["vendor"])
    return by, sources, dict(counts)


def replay(windows, clock, book, ids, train):
    data, (base, by) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            obs = by.get(t, {}).get(k)
            if obs and a < 0:
                p.update({arm: -a / 2 for arm, on in obs["rules"].items() if on})
            cells[k] = {
                **project(c, p),
                "volume": obs,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def timing(events):
    def score(cases):
        cities = defaultdict(list)
        for k, _, _, v in cases:
            cities[k].append(v)
        return mean(mean(v) for v in cities.values()) if cities else None

    def worst(groups):
        scores = [score(v) for v in groups]
        return min(scores) if scores and None not in scores else None

    keys = {k for k, *_ in events}
    years = {y for e in events for y in e[1:3]}
    return {
        "pairs": len(events),
        "cities": len(keys),
        "mean": score(events),
        "omit_city": worst([[e for e in events if e[0] != k] for k in keys]),
        "omit_year": worst([[e for e in events if y not in e[1:3]] for y in years]),
    }


def rank(series):
    groups = defaultdict(list)
    for k, v in series.items():
        for (i, a, x), (j, b, y) in combinations(v, 2):
            p, q = x["volume"], y["volume"]
            if (
                j - i < 6
                or p["vendor"] != q["vendor"]
                or x["observed_sign"] * y["observed_sign"] != -1
            ):
                continue
            for field in FIELDS:
                vote = order(p["delta"][field], q["delta"][field]) * x["observed_sign"]
                item = (k, a[:4], b[:4], (vote + 1) / 2)
                groups[field].append(item)
                if x["forecast_sign"]["A"] == y["forecast_sign"]["A"] == -1:
                    groups["down_" + field].append(item)
    return {k: timing(v) for k, v in groups.items()}


def audit(rows):
    series = defaultdict(list)
    years = Counter()
    events = []
    phases = [0] * 6
    last = {}
    spaced = []
    for i, w in enumerate(rows):
        t = w["origin"]
        years[t[:4]] += 0
        for k, c in w["cities"].items():
            if not c.get("volume"):
                continue
            series[k].append((i, t, c))
            if c["forecast_sign"]["B"] != c["forecast_sign"]["A"]:
                net = c["observed_sign"]
                events.append([t, k, net])
                years[t[:4]] += net
                phases[(int(t[5:7]) - 1) % 6] += net
                if i >= last.get(k, -6) + 6:
                    last[k] = i
                    spaced.append(c)
    return {
        **yearly.audit(rows),
        "rank": rank(series),
        "coverage": {
            k: {
                "n": len(v),
                "up": sum(c["observed_sign"] > 0 for _, _, c in v),
                "miss": sum(
                    c["observed_sign"] > 0 and c["forecast_sign"]["A"] < 0
                    for _, _, c in v
                ),
            }
            for k, v in series.items()
        },
        "actions": {
            "events": events,
            "spaced": paired(spaced, "B", "A"),
            "phases": phases,
            "without_two": sum(sorted(years.values())[:-2]),
        },
    }


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    for name in ("joint", "market16"):
        z = (stats | transfer)[name]["all"]["audit"]["rank"].get("down_mix", {})
        checks[name + "_timing"] = all(
            z.get(k) is not None and z[k] > 0.5
            for k in ("mean", "omit_city", "omit_year")
        )
    return {}
