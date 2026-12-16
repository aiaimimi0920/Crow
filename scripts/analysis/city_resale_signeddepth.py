"""Pair each monthly volume change with the price change for that same month."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from . import city_registered_volume as activity
from . import city_resale_dualorigin as union
from . import city_resale_spellnews as check
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def aligned(data, info):
    m = date.fromisoformat(info["reference_month"] + "-01")
    at = date.fromisoformat(info["issued_on"])
    v = activity.snapshot({t: q for t, q in data.items() if t <= m}, at)
    if v["end_month"] != info["reference_month"]:
        return {"status": "missing_current"}
    return v


def sustained(xs):
    return xs[-1] and sum(xs) >= 2


def evidence(seq, v):
    down = prod(2 * t + 1 for t in seq[:3]) < 2000**3
    weak = prod(2 * t + 1 for t in seq[3:]) < 2000**3
    better = [a + 1 < b for a, b in zip(seq[:3], seq[3:], strict=True)]
    ok = v["status"] == "ok"
    rises = [x > 0 for x in v["pairs"]] if ok else [False] * 3
    growth = ok and v["net"] > 0
    joint = [x and y for x, y in zip(better, rises, strict=True)]
    volume = down and growth and sustained(rises)
    price = down and sustained(better)
    both = volume and sustained(joint)
    return {
        "B": both,
        "C": volume,
        "Y": price,
        "P": volume and price,
        "H": both and weak,
    }


def replay(windows, clock, book, ids, train):
    data, (base, actual, printed) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            tag = None
            if t >= "2021-07" and (k in actual or len(ids) == 52):
                seq = prices(base[0][0], m, k, 6, info["issued_on"])
                v = aligned(actual[k], info) if k in actual else {"status": "outside"}
                plain = aligned(printed[k], info) if k == "深圳" else v
                flags = evidence(seq, v)
                flags["R"] = evidence(seq, plain)["B"]
                tag = {
                    "current": v["status"],
                    "page": plain["status"],
                    "changed": plain != v,
                    "price_only": a < 0 and flags["Y"],
                }
                if a < 0 and k in actual:
                    p.update({arm: -a / 2 for arm, on in flags.items() if on})
            cells[k] = {
                **project(c, p),
                "activity": tag,
                "year_end": info["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def effect(rows):
    return {
        "n": len(rows),
        "gain": sum(s > 0 for s in rows),
        "loss": sum(s < 0 for s in rows),
        "net": sum(rows),
    }


def audit(rows):
    groups = defaultdict(list)
    outside = []
    seen = {}
    events = []
    spaced = []
    phases = [0] * 6
    years = Counter()
    clocks = []
    for i, w in enumerate(rows):
        t = w["origin"]
        years[t[:4]] += 0
        for k, c in w["cities"].items():
            v = c.get("activity")
            if not v:
                continue
            if v["current"] == "outside":
                if v["price_only"]:
                    outside.append(c["observed_sign"])
                continue
            groups[k].append((t, c))
            f = c["forecast_sign"]
            if v["changed"]:
                clocks.append([t, k, v["page"], v["current"], f["R"] != f["B"]])
            if f["B"] != f["A"]:
                net = c["observed_sign"]
                events.append([t, k, net])
                years[t[:4]] += net
                phases[(int(t[5:7]) - 1) % 6] += net
                if i >= seen.get(k, -6) + 6:
                    seen[k] = i
                    spaced.append(c)
    cities = {}
    for k, seq in groups.items():

        def action(c, arm):
            return c["forecast_sign"][arm] != c["forecast_sign"]["A"]

        cities[k] = {
            "availability": dict(Counter(c["activity"]["current"] for _, c in seq)),
            "early": effect(
                [c["observed_sign"] for t, c in seq if t < "2025-12" and action(c, "B")]
            ),
            "arms": {
                a: effect([c["observed_sign"] for _, c in seq if action(c, a)])
                for a in "BCYPHR"
            },
        }
    return {
        **yearly.audit(rows),
        "detail": cities,
        "clocks": clocks,
        "outside": effect(outside),
        "actions": {
            "events": events,
            "phases": phases,
            "spaced": paired(spaced, "B", "A"),
            "without_two": sum(sorted(years.values())[:-2]),
        },
    }


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    detail = stats["joint"]["all"]["audit"]["detail"]
    for k in activity.CITIES:
        checks[k + "_survive"] = (
            min(detail[k]["early"]["net"], detail[k]["arms"]["B"]["net"]) > 0
        )
    return {}
