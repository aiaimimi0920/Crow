"""Evaluate auditable restriction changes without filling an unpublished day."""

from collections import Counter, defaultdict
from datetime import date, datetime
from fractions import Fraction
from statistics import median

from . import city_resale_firstdip as base
from .city_resale_opening_source import BY_CITY, CODES, MONTHS, ZONE, period
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def compare(prior, week):
    if not prior or len(week) != 7:
        raise ValueError("invalid signal window")
    if any("-" in day for day in prior + week):
        return None
    peak = [max(v) for v in zip(*[list(map(int, d)) for d in prior], strict=True)]
    now = [median(v) for v in zip(*[list(map(int, d)) for d in week], strict=True)]
    return {
        "peak": peak,
        "week": now,
        "pressure": peak[0] >= 2 or peak[1] >= 1 or peak[2] >= 2,
        "ease": peak != now and all(x >= y for x, y in zip(peak, now, strict=True)),
    }


def regions(snapshot, w):
    month = w["origin"][:7]
    public = datetime.fromisoformat(snapshot["date"]).astimezone(ZONE)
    dates = period(month)
    if (
        snapshot["origin"] != month
        or public.date() >= date.fromisoformat(w["origin"])
        or dates[-1] >= public.date()
        or w["origin"] > w["issued_on"]
        or snapshot["data"].keys() != set(CODES.values())
    ):
        raise ValueError("wrong policy vintage")
    out = {}
    for code, raw in snapshot["data"].items():
        if len(raw) != 3 * len(dates):
            raise ValueError("policy calendar gap")
        series = [raw[i : i + 3] for i in range(0, len(raw), 3)]
        old = [
            v
            for d, v in zip(dates, series, strict=True)
            if str(d)[:7] == w["reference_month"]
        ]
        out[code] = compare(old, series[-7:])
    return out


def decide(original, policy):
    dip = "P" in original["actions"]
    h = bool(policy and policy["pressure"])
    e = bool(policy and policy["ease"])
    flags = (dip and h and e, dip and h, h and e, dip)
    return {
        "actions": "".join(a for a, f in zip("PBCD", flags, strict=True) if f),
        "complete": policy is not None,
        "h": h,
        "e": e,
    }


def replay(g, cal, lag, book, parent):
    if set(book) != set(MONTHS):
        raise ValueError("missing snapshots")
    seq, donors = base.replay(g, cal, lag)
    out, series = [], {}
    for w in seq:
        t = w["origin"]
        if any(w[k] != parent[k].get(t, {}) for k in ("rows", "control")):
            raise ValueError("different first dip")
        plans = {}
        if t[:7] in book:
            plans = series[t] = regions(book[t[:7]], w)
        trial = {}
        for key in ("rows", "control"):
            trial[key] = (
                {k: decide(r, plans[BY_CITY[k]]) for k, r in w[key].items()}
                if plans
                else {}
            )
        cells = {k: apply(c, trial["rows"].get(k)) for k, c in w["cities"].items()}
        out.append({**{x: w[x] for x in CLOCK}, **trial, "cities": cells})
    return out, donors, series


def audit(tape, keys, cal, control):
    totals = base.audit(tape, keys, cal, control)["parts"]
    counts = Counter()
    by = defaultdict(list)
    for w in tape:
        for k, r in w["control" if control else "rows"].items():
            if k not in keys:
                continue
            counts.update(
                n=1, complete=int(r["complete"]), pressure=int(r["h"]), ease=int(r["e"])
            )
            for a in r["actions"]:
                by[a, BY_CITY[k], w["origin"]].append(w["cities"][k]["observed_sign"])
    pooled = {}
    for a in "PBCD":
        cells = {
            (k, t): Fraction(sum(v), len(v)) for (b, k, t), v in by.items() if b == a
        }
        pooled[a] = {
            "n": len(cells),
            "net": str(sum(cells.values())),
            "no_beijing": str(sum(x for (k, _), x in cells.items() if k != "BJ")),
        }
    return {"support": counts, "pooled": pooled, "parts": totals}
