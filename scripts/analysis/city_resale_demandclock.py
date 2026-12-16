"""Separate changes in the stock of new homes from implied sales velocity."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_signeddepth as depth
from . import city_resale_spellnews as check
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_monthly import select

ARMS = depth.ARMS
PAIRS = depth.PAIRS


def bounds(raw):
    value = raw.removesuffix("%")
    half = Fraction(1, 2 * 10 ** len(value.partition(".")[2]))
    base = Fraction(value)
    if raw.endswith("%"):
        base += 100
        base /= 100
        half /= 100
    if base <= half:
        raise ValueError("nonpositive inventory or rate")
    return base - half, base + half


def snapshot(row):
    if len(row) != 6 or any(x.endswith("%") != (i % 3 != 0) for i, x in enumerate(row)):
        raise ValueError("unexpected inventory units")
    return list(map(bounds, row))


def overlap(prior, now, rate):
    return prior[0] * rate[0] <= now[1] and prior[1] * rate[1] >= now[0]


def consistency(series):
    audit = defaultdict(list)
    for m, z in sorted(series.items()):
        prev = str(add_months(date.fromisoformat(m + "-01"), -1))[:7]
        if prev not in series or series[prev]["vendor"] != z["vendor"]:
            continue
        for k, r in z["cities"].items():
            old = series[prev]["cities"].get(k)
            if old:
                for name, j in [("stock", 0), ("duration", 3)]:
                    audit[name].append([m, k, overlap(old[j], r[j], r[j + 1])])
    return dict(audit)


def compare(a, b):
    return int(a[0] > b[1]) - int(a[1] < b[0])


def decision(r, sales, price):
    shorter = r[4][1] < 1
    speed = compare(r[1], r[4])
    stronger = shorter and speed > 0 and compare(r[2], r[5]) > 0
    demand = min(sales) > 0
    flags = {
        "B": stronger and demand and price > 1000,
        "C": shorter,
        "Y": shorter and speed < 0,
        "P": stronger,
        "H": stronger and demand,
        "R": demand and price > 1000,
    }
    return flags, {
        "current": str(speed) if shorter else "other",
        "changed": False,
        "speed": speed,
        "area": int(sales[0] > 0) - int(sales[0] < 0),
        "shrink": flags["H"],
    }


def replay(windows, clock, book, ids, train):
    data, (base, panels, inventory) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        m = add_months(date.fromisoformat(t).replace(day=1), -2)
        sales = select(panels, t, t, 2)
        available = select(inventory, t, t, 2)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            v = None
            if (
                k in sales
                and k in available
                and sales[k]["vendor"] == inventory[str(m)[:7]]["vendor"]
            ):
                tick = prices(base[0][1], m, k, 1, t)[0]
                flags, v = decision(available[k], sales[k]["new"], tick)
                if a < 0:
                    p.update({arm: -a / 2 for arm, on in flags.items() if on})
            cells[k] = {
                **project(c, p),
                "activity": v,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def attenuation(group):
    called = [v for yes, v in group if yes]
    if not called:
        return None
    return [
        len(group),
        len(called),
        sum(called),
        sum(v for yes, v in group) * len(called) / len(group),
    ]


def audit(rows):
    out = depth.audit(rows)
    out.pop("outside")
    groups = defaultdict(list)
    cross = Counter()
    months = {}
    for w in rows:
        errors = []
        for c in w["cities"].values():
            v = c.get("activity")
            if not v:
                continue
            y = c["observed_pct"]
            a = c["forecast_pct"]["A"]
            cross[f"{v['speed']}/{v['area']}"] += 1
            groups[v["current"]].append(c["observed_sign"])
            if a < 0:
                errors.append((v["shrink"], abs(a / 2 - y) - abs(a - y)))
        if z := attenuation(errors):
            months[w["origin"]] = z
    out["classes"] = {k: depth.effect(seq) for k, seq in groups.items()}
    out["speed_sales"] = dict(cross)
    out["shrink"] = months
    out["outside_pair"] = depth.effect(
        [q for t, k, q in out["actions"]["events"] if k not in ("北京", "深圳")]
    )
    return out


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]["audit"]
    checks["outside_pair"] = z["outside_pair"]["net"] > 0
    checks["transfer_gain"] = transfer["market16"]["all"]["pairs"]["B-A"]["net"] > 0
    return {}
