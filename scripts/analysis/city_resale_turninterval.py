"""Differences between two successive as-issued city volume snapshots."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_turnspan as prior
from .city_fold_harness import project
from .city_pmi_once import prices

ARMS = prior.ARMS
PAIRS = prior.PAIRS
extra_checks = prior.extra_checks


def interval(rows, anchors, t):
    day = date.fromisoformat(t + "-12")
    last = add_months(day, -1)
    if str(last)[:7] not in anchors:
        return "no_previous", None
    now = rows[anchors[t]["code"]]
    old = rows[anchors[str(last)[:7]]["code"]]
    for r, at in ((now, day), (old, last)):
        if r["ready"] >= at or r["end"] > at:
            raise ValueError("not a point-in-time anchor")
        if at - r["end"] > timedelta(days=14):
            return "stale", None
    if old["vendor"] != now["vendor"]:
        return "vendor", None
    if old["end"].year != now["end"].year:
        return "year", None
    weeks, rest = divmod((now["end"] - old["end"]).days, 7)
    if rest or not 3 <= weeks <= 6:
        return "length", None
    series = [now]
    for j in range(1, weeks):
        end = now["end"] - timedelta(weeks=j)
        batch = [
            r
            for r in rows.values()
            if r["vendor"] == now["vendor"] and r["end"] == end and r["ready"] < day
        ]
        series.append(max(batch, key=lambda r: (r["listed"], r["code"]), default=None))
    return str(weeks), [*series, old]


def signal(series, k):
    now = series[0]["cities"].get(k)
    old = series[-1]["cities"].get(k)
    if not now or not old:
        return "missing_pair", None
    delta = prior.change(now, old)
    if delta is None:
        return "nonpositive_bound", None
    weeks = series[:-1]
    full = all(w and k in w["cities"] for w in weeks)
    if full:
        diff = 10 * (now[2] - old[2]) - sum(w["cities"][k][0] for w in weeks)
        if abs(2 * diff) > 20 + len(weeks):
            return "conflict", None
    return "checked" if full else "unchecked", {
        "safe": delta[0],
        "center": delta[1],
        "week": now[1],
        "year": now[3],
    }


def choose(f, seq, v):
    d = f["D"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"], A=f["B"], P=f["P"])
    tag = None
    if v and v["safe"] and d:
        price = (prod(seq[-3:]) - 10**9) * d
        tag = (
            ("agree" if d * v["safe"] > 0 else "oppose")
            + "/"
            + ("trend" if price > 0 else "reversal" if price < 0 else "flat")
        )
        old = prior.decide(d, seq, v, False)
        for new, a in zip("BCHY", "BACY", strict=True):
            if old[a]:
                p[new] = -d / 2
        if price < 0 and d * v["safe"] < 0 and d * v["week"] < 0:
            p["R"] = -d / 2
    return p, tag


def replay(windows, clock, book, ids, train):
    data, (pair, series, intervals) = book
    out = []
    for w in prior.replay(windows, clock, (data, (pair, series)), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        label, period = intervals.get(t[:7], ("no_anchor", None))
        cells = {}
        for k, c in w["cities"].items():
            status, v = (
                signal(period, k) if period and k in prior.TARGETS else (label, None)
            )
            seq = prices(pair[0], m, k, 12, info["issued_on"]) if v else None
            p, tag = choose(c["forecast_pct"], seq, v)
            cells[k] = {
                **project(c, p),
                "span": status,
                "volume": v,
                "alignment": tag,
                "weeks": label,
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(Counter)
    periods = Counter()
    for w in rows:
        t = w["origin"]
        if not "2022" <= t < "2026":
            continue
        periods[next(iter(w["cities"].values()))["weeks"]] += 1
        for c in w["cities"].values():
            tag = c["alignment"]
            if tag:
                s = c["forecast_sign"]["D"]
                by[tag]["n"] += 1
                by[tag]["hits"] += int(c["observed_sign"] == s)
                by[tag]["recoverable"] += int(c["observed_sign"] == -s)
    return {**prior.audit(rows), "periods": dict(periods), "alignment": dict(by)}
