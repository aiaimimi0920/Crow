"""Regional mobility warnings under the post-reform MOT passenger definition."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from statistics import mean, median

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_stockflow import capture
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
DIRECT = {"北京", "天津", "重庆"}


def available(records, origin, issued):
    t = date.fromisoformat(origin)
    for lag in (1, 2):
        m = add_months(t, -lag)
        current = records.get(str(m)[:7])
        if not current or current["public_by_day"] >= issued:
            continue
        prev = records.get(str(add_months(m, -1))[:7])
        if m.month <= 2 or not prev or prev["public_by_day"] >= issued:
            return None
        return str(m)[:7], prev["rates"], current["rates"]
    return None


def signal(q, old, new):
    a = [x - y for x, y in zip(new[q], old[q], strict=True)]
    rel = [z - (x - y) for z, x, y in zip(a, new["总计"], old["总计"], strict=True)]
    lead = [x - y for x, y in zip(new[q], new["总计"], strict=True)]
    joint = [x > 1 and y > 2 for x, y in zip(a, rel, strict=True)]
    return {
        "B": all(joint),
        "A": min(a) > 1,
        "C": min(rel) > 2,
        "Y": min(lead) > 1,
        "P": joint[0],
        "H": all(joint[1:]),
        "R": all(joint) and q in DIRECT,
    }, median(rel)


def replay(windows, clock, book, ids, train):
    data, (pair, (region, records)) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        obs = available(records, t, clock[t]["issued_on"])
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            info = None
            if obs and direction(d) < 0:
                q = region[k]
                flags, score = signal(q, *obs[1:])
                p.update({a: -d / 2 for a, flag in flags.items() if flag})
                info = (obs[0], q, score)
            cells[k] = {
                **project(c, p),
                "year_end": clock[t]["reference_month"],
                "mobility": info,
            }
        out.append({"origin": t, "cities": cells})
    return out


def review(rows, scope):
    by_area = defaultdict(list)
    exposure = []
    actions = []
    monthly = []
    credit = defaultdict(Fraction)
    for w in rows:
        risks = {}
        price = {}
        up = set()
        for k, c in w["cities"].items():
            if not c.get("mobility"):
                continue
            stamp, q, score = c["mobility"]
            if scope != "all" and (q in DIRECT) != (scope == "direct"):
                continue
            exposure.append(c)
            risks[k] = score
            price[k] = c["forecast_pct"]["D"]
            if c["observed_sign"] > 0:
                up.add(k)
            if c["forecast_sign"]["B"] > 0:
                by_area[w["origin"], q].append(c)
                actions.append([w["origin"], q, k, c["observed_sign"]])
        if risks:
            n = len(risks) // 4
            result = {
                "passengers": capture(risks, up),
                "price": capture(price, up),
                "random": Fraction(n * len(up), len(risks)),
            }
            for name, v in result.items():
                credit[name] += v
            monthly.append(
                [w["origin"], stamp, len(risks), len(up), n, *map(str, result.values())]
            )
    net = defaultdict(int)
    averages = []
    for (_, q), cs in by_area.items():
        gain = paired(cs, "B", "D")["net"]
        net[q] += gain
        averages.append(Fraction(gain, len(cs)))
    return {
        "actions": actions,
        "months": monthly,
        "capture": {k: str(v) for k, v in credit.items()},
        "areas": len(by_area),
        "area_mean": float(mean(averages)) if averages else None,
        "by_region": dict(net),
        "without_best": sum(net.values()) - max([0, *net.values()]),
        "pairs": {a: paired(exposure, a, "D") for a in ARMS if a not in "ND"},
    }


def audit(rows):
    return {
        **yearly.audit(rows),
        "mobility": {k: review(rows, k) for k in ("all", "direct", "province")},
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]["audit"]["mobility"]
    a = z["all"]
    checks["region_robust"] = a["without_best"] > 0 and a["area_mean"] > 0
    checks["gain_with_mae"] = (
        a["pairs"]["B"]["net"] > 0 and a["pairs"]["B"]["mae_delta_pp"] <= 0
    )
    for name in ("all", "province"):
        v = z[name]["capture"]
        checks["capture_" + name] = all(
            Fraction(v["passengers"]) > Fraction(v[k]) for k in ("price", "random")
        )
    return {}
