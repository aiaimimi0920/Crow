"""Forecast PBC household credit rollover from the known portion of the quarter."""

from collections import Counter, defaultdict
from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_credit import signal
from .city_fold_harness import project
from .city_resale_vetoshare import gain, spread

PAIRS = ("J-N", "B-N", "B-J", "D-J", "R-J", "L-J", "H-J")


def expression(cal, at):
    terms = {}
    sums = {}
    for m, (day, r) in cal.items():
        if day > at:
            continue
        if "ytd" in r:
            terms[m] = r["ytd"]
            sums[m] = Counter({m: 1})
        elif "monthly" in r:
            prev = add_months(m, -1)
            if m.month != 1 and prev not in sums:
                continue
            terms[m] = r["monthly"]
            sums[m] = Counter() if m.month == 1 else sums[prev].copy()
            sums[m][m] += 1
    return sums, terms


def change(sums, m, length):
    result = Counter()
    for end, sign in ((m, 1), (add_months(m, -12), -1)):
        before = add_months(end, -length)
        refs = [(end, sign)]
        if end.month != length:
            refs.append((before, -sign))
            if end.month < length:
                refs.append((date(end.year - 1, 12, 1), sign))
        for key, mult in refs:
            if key not in sums:
                return None
            for d, n in sums[key].items():
                result[d] += n * mult
    return result


def estimate(terms, *parts):
    if None in parts:
        return None
    coefficients = Counter()
    for v in parts:
        coefficients.update(v)
    delta = sum(terms[k]["flow_yi"] * n for k, n in coefficients.items())
    radius = sum(terms[k]["tick_yi"] * abs(n) for k, n in coefficients.items()) / 2
    return {
        "delta": delta,
        "radius": radius,
        "sign": int(delta > radius) - int(delta < -radius),
    }


def roll(cal, at):
    ref = signal(cal, at)
    result = {"month": ref["month"], "sign": ref["sign"], "state": ref["state"]}
    if ref["state"] != "usable":
        return result
    sums, terms = expression(cal, at)
    m = date.fromisoformat(ref["month"] + "-01")
    last, two, q = [change(sums, m, size) for size in (1, 2, 3)]
    if estimate(terms, q) != {
        "delta": ref["delta_yi"],
        "radius": ref["radius_yi"],
        "sign": ref["sign"],
    }:
        raise ValueError("credit reconstruction mismatch")
    return {
        **result,
        "two": estimate(terms, two),
        "last": estimate(terms, last),
        "repeat": estimate(terms, two, last),
    }


def stamps(seq, meta, cal):
    out = {}
    for w in seq:
        t = w["origin"]
        if any(
            meta[t][k] != w[k] for k in ("issued_on", "reference_month", "target_month")
        ):
            raise ValueError("wrong pressure edition")
        votes = meta[t]["votes"]
        r = roll(cal, date.fromisoformat(w["issued_on"]) - timedelta(days=1))
        if r["sign"] != votes["C"]:
            raise ValueError("credit vote differs")
        out[t] = {**r, "votes": votes}
    return out


def decide(c, r):
    f = c["forecast_pct"]
    side = c["forecast_sign"]["J"]
    calls = {"N": f["N"], **dict.fromkeys("JBDRLH", f["J"])}
    if (
        not c["eligible"]
        or c["high"]
        or c["forecast_sign"]["U"] != side
        or c["net"] * side <= 0
    ):
        return calls
    v = r["votes"]
    if v["C"] != side or v["S"] != -side or v["W"] != -side:
        return calls
    b, l, h = [
        r[k] is not None and r[k]["sign"] == -side for k in ("two", "last", "repeat")
    ]
    flags = {"D": True, "B": b, "L": l, "R": h, "H": b and h}
    calls.update({k: -f["J"] / 2 for k, take in flags.items() if take})
    return calls


def apply(rows, info):
    return [
        {
            **w,
            "credit": info.get(w["origin"]),
            "cities": {
                k: project(c, decide(c, info.get(w["origin"])))
                for k, c in w["cities"].items()
            },
        }
        for w in rows
    ]


def monthly(info, cal):
    records = []
    for t, r in info.items():
        if not r["sign"] or not r["two"] or not r["two"]["sign"]:
            continue
        m = add_months(date.fromisoformat(r["month"] + "-01"), 1)
        if m not in cal:
            continue
        future = signal(cal, cal[m][0])
        if future["month"] != str(m)[:7] or not future["sign"]:
            continue
        records.append([t, r["month"], r["sign"], r["two"]["sign"], future["sign"]])
    return records


def audit(rows):
    steps = defaultdict(list)
    tape = []
    outside = 0
    for i, w in enumerate(rows):
        actions = []
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            for b in "JN":
                if f["B"] != f[b]:
                    steps["B-" + b].append((i, k, gain(c, "B", b)))
            if f["D"] == f["J"]:
                continue
            take = f["B"] != f["J"]
            delta = gain(c, "D", "J")
            if take and w["origin"][:4] not in ("2014", "2021"):
                outside += delta
            actions.append([k, take, delta])
        if actions:
            later = rows[i + 1]["credit"] if i + 1 < len(rows) else None
            tape.append(
                {
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "info": w["credit"],
                    "next": {k: later[k] for k in ("month", "votes")}
                    if later
                    else None,
                    "actions": actions,
                }
            )
    return {
        "steps": {k: spread(v) for k, v in steps.items()},
        "outside": outside,
        "tape": tape,
    }
