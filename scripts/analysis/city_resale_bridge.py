"""Audit surviving dual triggers, then test mortgage confirmation of local turns."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_layers import path
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest
from .run_city_market_force import median2
from .run_city_range import majority, signals
from .run_city_tracking_error import history

ARMS = "NBDMVFAP"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def origin(f, r, strength, typical, local, market, votes, equity):
    q = direction(f["Q"])
    force = bool(q and r == -q and typical is not None and strength > typical)
    protect = sum(votes[k] == q for k in "SWC") >= 2 or (
        equity and equity["realty"] == equity["broad"] == q
    )
    span = bool(q and local == market == -q and not protect)
    if f["T"] != (-f["Q"] / 2 if force or span else f["Q"]):
        raise ValueError("unmatched dual trigger")
    return "both" if force and span else "force" if force else "range" if span else None


def attribute(proxy, stage, calendars, ref, finance, stocks, scenario):
    out = defaultdict(dict)
    for name, p in proxy.items():
        cal = calendars[name]
        for w, e in zip(
            p[stage]["windows"][-156:],
            stocks[name][stage]["windows"][-156:],
            strict=True,
        ):
            t = w["origin"]
            if t != e["origin"] or w["issued_on"] != e["issued_on"]:
                raise ValueError("equity calendar mismatch")
            m = date.fromisoformat(w["reference_month"] + "-01")
            at = date.fromisoformat(w["issued_on"])
            r = scenario[t]["R"]
            keys = tuple(w["cities"])
            h = history(cal, ref, m, at, keys) if r else {}
            strength = 6 * r * median2(ref, m, at) if r else 0
            local = signals(cal, keys, m, at)
            market = majority(signals(ref, tuple(ref[m][1]), m, at))
            for k, c in w["cities"].items():
                out[t][k] = origin(
                    c["forecast_pct"],
                    r,
                    strength,
                    h.get(k, {}).get("local2"),
                    local.get(k, {}).get("change"),
                    market.get("change"),
                    finance[t]["votes"],
                    e["equity"],
                )
    return out


def loan(r, s):
    if not r:
        return dict.fromkeys("BMVFA", False)
    m, d, t, a = [
        r[z + "_yoy_tenths"]
        for z in ("mortgage", "deposit", "sales_value", "residential")
    ]

    def leads(x, y):
        return x is not None and y is not None and s * (x - y) > 1

    def same(x):
        return x is not None and s * x > 0

    return {
        "B": same(m) and leads(m, t),
        "M": same(m),
        "V": leads(m, t),
        "F": same(d) and leads(d, t),
        "A": same(m) and leads(m, a),
    }


def calls(f, last, r, lag):
    n = f["N"]
    p = dict.fromkeys(ARMS, n)
    s = -direction(n)
    if path(f).endswith("T" if "T" in f else "N") and (last - 1000) * s > 0:
        for a, v in {**loan(r, s), "D": True, "P": loan(lag, s)["B"]}.items():
            if v:
                p[a] = -n / 2
    return p


def replay(windows, clock, book, ids, train):
    own, records, branches = book
    rows = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        r = latest(records, t, at)
        lag = None
        if r:
            old = str(
                add_months(date.fromisoformat(r["observation_month"] + "-01"), -3)
            )[:7]
            lag = next(
                (
                    v
                    for v in records
                    if v["observation_month"] == old and v["public_by_day"] < at
                ),
                None,
            )
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = calls(f, prices(own, m, k, 1, at)[0], r, lag)
            cells[k] = {
                **project(c, p),
                "source": branches[t][k] if "T" in f else None,
                "prior": f,
                "month": r["observation_month"] if r else None,
            }
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    outside = []
    months = {}
    for w in rows:
        t = w["origin"]
        events = []
        for c in w["cities"].values():
            if c.get("source"):
                by[c["source"]].append(project(c, c["prior"]))
            if t[:4] not in ("2015", "2021", "2023"):
                outside.append(c)
            if c["forecast_sign"]["N"] != c["forecast_sign"]["B"]:
                events.append(c)
        if events:
            months[t] = {**paired(events, "B", "N"), "month": events[0]["month"]}
    return {
        "attribution": {k: paired(cs, "T", "Q") for k, cs in by.items()},
        "months": months,
        "outside": {a: paired(outside, a, "N")["net"] for a in ARMS[1:]},
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["outside"] = g["audit"]["outside"]["B"] > 0
    return {}
