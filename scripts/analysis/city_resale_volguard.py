"""Bounds on the effect of missing monthly counts; no imputed point forecasts."""

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_demandbridge import LOCAL
from .city_resale_flatfill import history
from .city_resale_yearmean import update


def span(data, orders, m, at):
    records = [r for r in data.get(m, ()) if not r.indexed and r.public < at]
    if records:
        values = [r.units for r in records]
        return min(values), max(values)
    low, high = 1, None
    for r in orders:
        if r["published"] >= str(at) or r["month"] != str(add_months(m, 1))[:7]:
            continue
        n = int(r["units"])
        if int(r["change_per_mille"]) > 0:
            high = min(n - 1, high) if high is not None else n - 1
        else:
            low = max(low, n + 1)
    if high is not None and low > high:
        raise ValueError("inconsistent growth directions")
    return low, high


def increasing(bands, possible):
    # All four inequalities are monotone in the same direction in one window.
    left = [r[0 if possible else 1] for r in bands[:3]]
    right = [r[1 if possible else 0] for r in bands[3:]]
    before = [r[2] for r in bands[:3]]
    after = [r[2] for r in bands[3:]]
    if None in left:
        return False
    if None not in right and sum(right) * sum(before) <= sum(left) * sum(after):
        return False
    flags = [
        y is None or y * d > x * e
        for x, y, d, e in zip(left, right, before, after, strict=True)
    ]
    return flags[-1] and sum(flags) >= 2


def ranges(data, orders, t):
    at = date.fromisoformat(t)
    months = [add_months(at.replace(day=1), i) for i in range(-6, 0)]
    bands = [(*span(data, orders, m, at), (add_months(m, 1) - m).days) for m in months]
    return {
        "bands": bands,
        "certain": increasing(bands, False),
        "possible": increasing(bands, True),
    }


def signal(fall, positive, current, previous):
    if not fall:
        return ""
    sure = current["certain"] and previous["certain"]
    possible = current["possible"] and previous["possible"]
    return "".join(
        a
        for a, f in zip(
            "PABCD",
            (positive and sure, sure, positive, positive and possible, possible),
            strict=True,
        )
        if f
    )


def alerts(rows, cal, data, orders):
    trace = {}
    trail = {}
    ledger = []
    for i, w in enumerate(rows):
        t = w["origin"]
        m = date.fromisoformat(t).replace(day=1)
        if i and add_months(m, -1) != date.fromisoformat(rows[i - 1]["origin"]).replace(
            day=1
        ):
            raise ValueError("missing origin")
        months = [add_months(m, j) for j in range(-7, -1)]
        if any(q in cal and str(cal[q][0]) >= t for q in months):
            raise ValueError("late price")
        for k, c in w["cities"].items():
            up = c["forecast_sign"]["J"] > 0
            fall = all(q in cal and cal[q][1].get(k, 1000) < 1000 for q in months)
            v = (
                ranges(data[k], orders if k == "北京" else [], t)
                if k in LOCAL
                else {"certain": False, "possible": False}
            )
            flags = ""
            if k in trail:
                last, prev = trail[k]
                flags = signal(fall, up and last, v, prev)
                if flags:
                    ledger.append([t, k, flags, prev, v])
            trail[k] = (up, v)
            trace[t, k] = flags
    return trace, ledger


def replay(g, cal, lag, data, orders):
    rows = g["windows"]
    trace, ledger = alerts(rows, cal, data, orders)
    tape = []
    for i, w in enumerate(rows):
        m = history(cal, w, lag)[-1]
        cells = {}
        for k, c in w["cities"].items():
            calls = ""
            if c["forecast_sign"]["J"] < 0:
                for pos in range(i, max(i - lag - 1, -1), -1):
                    t = rows[pos]["origin"]
                    if date.fromisoformat(t).replace(day=1) < m:
                        raise ValueError("expired alert")
                    calls += trace.get((t, k), "")
            cells[k] = update(c, "".join(a for a in "PABCD" if a in calls))
        tape.append({**w, "cities": cells})
    return tape, ledger


def audit(rows, members):
    log = []
    for w in rows:
        for k in members:
            c = w["cities"][k]
            flags = c["flags"]
            if not flags:
                continue
            if (
                ("P" in flags and not all(a in flags for a in "ABCD"))
                or ("A" in flags and "D" not in flags)
                or ("C" in flags and "B" not in flags)
            ):
                raise ValueError("inconsistent nesting")
            log.append([w["origin"], k, flags, c["observed_sign"]])

    def totals(events):
        return {
            "n": len(events),
            "up": sum(y > 0 for *_, y in events),
            "down": sum(y < 0 for *_, y in events),
            "net": sum(y for *_, y in events),
        }

    unknown = {}
    for core, outer in (("P", "C"), ("A", "D")):
        extra = [r for r in log if outer in r[2] and core not in r[2]]
        unknown[core] = {k: totals([r for r in extra if r[1] == k]) for k in LOCAL}
    return {
        "moves": log,
        "unknown": unknown,
        "local_B": totals([r for r in log if "B" in r[2] and r[1] in LOCAL]),
        "other_B": totals([r for r in log if "B" in r[2] and r[1] not in LOCAL]),
    }
