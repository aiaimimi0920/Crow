"""Bounds on missing daily observations and a separate next-vintage audit."""

from collections import Counter
from datetime import date
from itertools import pairwise

from src.analysis.six_month.contracts import add_months

from . import city_resale_firstdip as base
from . import city_resale_opening as previous
from .city_resale_opening_source import BY_CITY, period
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def observations(snapshot, region, month, ref):
    data = snapshot["data"][region]
    days = period(snapshot["origin"])
    seq = [data[j : j + 3] for j in range(0, len(data), 3)]
    known = list(zip(days, seq, strict=True))
    old = [v for d, v in known if str(d)[:7] == ref]
    week = [v for d, v in known if str(d)[:7] == month and d.day <= 7]
    if len(week) != 7 or not 28 <= len(old) <= 31:
        raise ValueError("unmatched calendar")
    return old, week


def extrema(week, limits):
    return [
        sorted(top if day[i] == "-" else int(day[i]) for day in week)[3]
        for i, top in enumerate(limits)
    ]


def bounds(old, week):
    if any("-" in day for day in old):
        return None
    peak = [max(int(s[i]) for s in old) for i in range(3)]
    pressure = any(x >= h for x, h in zip(peak, (2, 1, 2), strict=True))

    def eased(now):
        return (
            pressure
            and now != peak
            and all(x <= y for x, y in zip(now, peak, strict=True))
        )

    last = max((i for i, v in enumerate(week, 1) if "-" not in v), default=0)
    return {
        "last": last,
        "edge": last >= 4 and eased(list(map(int, week[last - 1]))),
        "certain": eased(extrema(week, [3, 2, 3])),
        "possible": eased(extrema(week, [0, 0, 0])),
    }


def decide(r, q):
    dip = "P" in r["actions"]
    flags = (
        (dip and q["edge"], q["edge"], dip and q["certain"], dip and q["possible"])
        if q
        else (False,) * 4
    )
    return {
        "actions": "".join(a for a, f in zip("PBCD", flags, strict=True) if f),
        "complete": q is not None,
        "certain": bool(q and q["certain"]),
        "possible": bool(q and q["possible"]),
    }


def enabled(r):
    return bool(r and r["pressure"] and r["ease"])


def replay(g, cal, lag, book, parent):
    tape, donors = base.replay(g, cal, lag)
    out, series = [], {}
    changes = Counter()
    for w in tape:
        t = w["origin"]
        plans = {}
        if t[:7] in book:
            snapshot = book[t[:7]]
            prior = previous.regions(snapshot, w)
            if parent["policy"][t] != prior:
                raise ValueError("policy drift")
            series[t] = plans
            for region, v in prior.items():
                q = plans[region] = bounds(
                    *observations(snapshot, region, t[:7], w["reference_month"])
                )
                if v and not (q["certain"] == q["possible"] == enabled(v)):
                    raise ValueError("complete week mismatch")
                if q and q["edge"] and not enabled(v):
                    changes["added_incomplete" if not v else "added_complete"] += 1
                if enabled(v) and not q["edge"]:
                    changes["removed"] += 1
        trial = {}
        for key in ("rows", "control"):
            trial[key] = (
                {k: decide(r, plans[BY_CITY[k]]) for k, r in w[key].items()}
                if plans
                else {}
            )
        cells = {k: apply(c, trial["rows"].get(k)) for k, c in w["cities"].items()}
        out.append({**{x: w[x] for x in CLOCK}, **trial, "cities": cells})
    return out, donors, series, changes


def revisions(book):
    """Audit only. Never called by replay; always compare the same two windows."""
    counts = Counter()
    dates = sorted(book)
    for t, u in pairwise(dates):
        ref = str(add_months(date.fromisoformat(t + "-01"), -1))[:7]
        for k in book[t]["data"]:
            a, b = [observations(book[x], k, t, ref) for x in (t, u)]
            x, y = previous.compare(*a), previous.compare(*b)
            counts.update(
                n=1,
                filled=int(not x and bool(y)),
                lost=int(bool(x) and not y),
                revised=int(bool(x and y) and a != b),
                both=int(bool(x and y)),
                added=int(not enabled(x) and enabled(y)),
                removed=int(enabled(x) and not enabled(y)),
                added_full=int(bool(x) and not enabled(x) and enabled(y)),
            )
    return counts


def audit(tape, keys, cal, control):
    # Adapt only the two count slots in the frozen parent scorer.
    field = "control" if control else "rows"
    scoring = [
        {
            **w,
            field: {
                k: dict(r, h=r["certain"], e=r["possible"]) for k, r in w[field].items()
            },
        }
        for w in tape
    ]
    q = previous.audit(scoring, keys, cal, control)
    q["complete_month"] = q["support"].pop("complete")
    q["certain"] = q["support"].pop("pressure")
    q["possible"] = q["support"].pop("ease")
    seq = [w for w in tape if w["reference_month"] not in ("2022-05", "2022-11")]
    q["excluded"] = base.audit(seq, keys, cal, control)["parts"]["all"]["P"]
    return q


def paired(a, b):
    def index(tape):
        return {
            (w["reference_month"], k): w["cities"][k]["observed_sign"]
            for w in tape
            for fields in ("rows", "control")
            for k, r in w[fields].items()
            if "P" in r["actions"]
        }

    left, right = index(a), index(b)
    common = sorted(left.keys() & right.keys())
    return {
        "initial_only": len(left) - len(common),
        "revision_only": len(right) - len(common),
        "common": [[m, k, left[m, k], right[m, k]] for m, k in common],
    }
