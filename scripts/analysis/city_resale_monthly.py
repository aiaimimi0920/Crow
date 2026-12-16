"""Cross-period check of the crest rule with fully dated monthly resale area."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_crest import apply, market_limit
from .city_reversal_metrics import paired

ARMS = "NBDWATHCM"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def select(data, t, at, lag, *, relaxed=False):
    key = str(add_months(date.fromisoformat(t).replace(day=1), -lag))[:7]
    doc = data.get(key)
    if not doc or doc["ready"] >= at or not (relaxed or doc["complete"]):
        return {}
    return doc["cities"]


def forecasts(n, ticks, limit, cur, fresh, alt):
    def predict(row):
        pair = (10 * row["yoy"], None) if row else None
        return apply(n, ticks, limit, None, pair, None)

    p = predict(cur)
    out = {a: p[a] for a in "NBDWAT"}
    out["H"] = predict(fresh)["B"]
    out["C"] = p["W"] if cur and cur["mom"] * direction(n) < 0 else n
    out["M"] = predict(alt)["B"]
    return out


def replay(windows, clock, book, ids, train):
    own, peers, data = book
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        cur = select(data, t, at, 2)
        fresh = select(data, t, at, 1)
        alt = select(data, t, at, 2, relaxed=True)
        limit = market_limit(peers, m, at) if alt or fresh else None
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            if k in alt or k in fresh:
                p = forecasts(
                    n,
                    prices(own, m, k, 12, at),
                    limit,
                    cur.get(k),
                    fresh.get(k),
                    alt.get(k),
                )
            cells[k] = {
                **project(c, p),
                "area": cur.get(k),
                "fresh": k in fresh,
                "relaxed": k in alt,
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    truth = Counter()
    changes = []
    counts = Counter()
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            counts["H"] += bool(c.get("fresh"))
            counts["M"] += bool(c.get("relaxed"))
            r = c.get("area")
            if not r:
                continue
            truth[c["observed_sign"]] += 1
            by[r["vendor"]].append(c)
            by[t[:4]].append(c)
            by[k].append(c)
            if k != "北京":
                by["outside"].append(c)
            if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]:
                changes.append(
                    [t, k, c["forecast_sign"]["N"], c["observed_sign"], r["yoy"]]
                )
    return {
        "by": {k: paired(cs, "B", "N") for k, cs in by.items()},
        "truth": dict(truth),
        "changes": changes,
        "counts": dict(counts),
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "WATHC":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    by = g["audit"]["by"]
    for k in ("outside", "万得", "同花顺"):
        checks[k] = k in by and by[k]["net"] > 0
    checks["omit_year"] = g["pairs"]["B-N"]["net"] > max(
        (v["net"] for k, v in by.items() if k.isdigit()), default=0
    )
    return {}
