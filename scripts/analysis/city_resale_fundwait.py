"""Wait for the first full month after a mortgage report, keeping releases frozen."""

from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_resale_bankyear import outcomes
from .city_resale_bjfunding import CITY
from .city_resale_bjhalf import compare, counts, same
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def news(events, t, issued, mode):
    month = t.replace(day=1)
    start = add_months(month, -2)
    stop = add_months(month, -1)
    prior = add_months(month, -3)
    if issued < t or issued.replace(day=1) != month or t.day != 12:
        raise ValueError("unexpected registration clock")
    bucket = []
    after = []
    earlier = False
    for day, key, h, _, _ in events:
        d = day + timedelta(days=7 if mode == "delay" else 0)
        if h is None or d >= issued or d < prior:
            continue
        if d < start:
            earlier = True
        elif d < stop:
            bucket.append((key, h))
        else:
            after.append((key, h))
    if not bucket:
        return None
    s = bucket[0][1]
    if (mode == "first" and earlier) or any(x != s for _, x in bucket + after):
        s = 0
    return {
        "ids": [k for k, _ in bucket],
        "later": [k for k, _ in after],
        "previous": earlier,
        "vote": s,
    }


def volume(book, t, lag):
    m = t.replace(day=1)
    current = add_months(m, -1)
    base = add_months(m, -lag)
    if "2016-10" in (str(base)[:7], str(current)[:7]):
        return None, False
    now = book[str(t)]["units"][0]
    old = book.get(str(add_months(t, 2 - lag)))
    if not old or not now or not old["units"][1]:
        return None, True
    return same(compare(now, counts(current), old["units"][1], counts(base))), False


def decision(h, s, v, short):
    press = h and s == -h
    change = h and v == -h
    return (
        ("P" if press and change else "")
        + ("B" if press and short == s else "")
        + ("C" if press else "")
        + ("D" if change else "")
    )


def replay(g, book, events, mode):
    tape = []
    evidence = {}
    for w in g["windows"]:
        origin = w["origin"]
        t = date.fromisoformat(origin)
        r = news(events, t, date.fromisoformat(w["issued_on"]), mode)
        s = r["vote"] if r else 0
        v, missing = volume(book, t, 3)
        short = book[origin]["change"]
        if r:
            evidence[origin] = {**r, "flow": v, "gap": missing, "short": short}
        a = decision(w["cities"][CITY]["forecast_sign"]["A"], s, v, short)
        rows = {CITY: {"actions": a}} if a else {}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, evidence


def bounds(ledger, book, lag):
    # Post-score outer envelope only. Shared missing months need not admit all
    # combinations simultaneously; never use these choices as predictions.
    speed = "C" if lag == 3 else "B"
    rows = [r for r in ledger if speed in r["actions"]]
    report = {}
    for period, late in (("early", False), ("late", True)):
        pool = [r for r in rows if (r["origin"] >= "2019-10") == late]
        fixed = [r for r in pool if "P" in r["actions"]]
        gaps = [
            r for r in pool if volume(book, date.fromisoformat(r["origin"]), lag)[1]
        ]
        if any("P" in r["actions"] for r in gaps):
            raise ValueError("missing volume cannot confirm")
        base = outcomes(fixed)
        report[period] = {
            "speed": [r["origin"] for r in pool],
            "gaps": [r["origin"] for r in gaps],
            "fixed": base,
            "range": [
                base["net"] + sum(op(0, r["net"]) for r in gaps) for op in (min, max)
            ],
        }
    return report
