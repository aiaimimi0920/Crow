"""Sector weakness on the same strictly prior trading sessions as property."""

from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction

from .city_resale_bankrotation import periods
from .city_resale_chainlead_source import FIRST_WEEK
from .city_resale_flatfill import history
from .city_resale_yearmean import update


def observe(days, prices, issued):
    at = date.fromisoformat(issued)
    if at > days[-1]:
        raise ValueError("review stale quotes")
    i = bisect_left(days, at)
    if i < 64:
        return {"skip": "history"}
    span = days[i - 64 : i]
    if any((d.year, d.month) == (2016, 11) for d in span):
        return {"skip": "conflict"}
    start, stop = span[0], span[-1]

    def ratio(code):
        v = prices[code]
        return Fraction(v[stop]) / Fraction(v[start])

    a, b, m, r = map(ratio, ("980048", "980028", "399317", "399393"))
    both = max(a, b) < m
    arms = both, a < m, b < m, both and max(a, b) < 1, both and start >= FIRST_WEEK
    return {
        "start": str(start),
        "stop": str(stop),
        "flags": "".join(k for k, v in zip("PABCD", arms, strict=True) if v),
        "property": r < m,
    }


def replay(g, cal, lag, days, prices):
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        q = observe(days, prices, w["issued_on"])
        if "skip" not in q:
            old = w["rotation"]
            if (
                q["start"] != old["start"]
                or q["stop"] != old["stop"]
                or q["property"] != ("B" in old["flags"])
            ):
                raise ValueError("misaligned property comparator")
        cells = {}
        for k, c in w["cities"].items():
            on = c["broad_stall"]
            if on and c["forecast_sign"]["J"] != 1:
                raise ValueError("not a positive call")
            cells[k] = {
                **update(c, q.get("flags", "") if on else ""),
                "broad_stall": on,
                "support_key": c["support_key"],
            }
        tape.append({**w, "cities": cells, "chain": q})
    return tape


def audit(seq, members, suspect):
    counts: Counter = Counter()
    votes = defaultdict(Counter)
    ledger = []
    for w in seq:
        q = w["chain"]
        if "skip" not in q:
            counts["windows"] += 1
            late = q["start"] >= str(FIRST_WEEK)
            clean = not any(q["start"] <= str(d) <= q["stop"] for d in suspect)
            counts["clean_windows"] += clean
        for k in members:
            c = w["cities"][k]
            if not c["broad_stall"]:
                continue
            counts["eligible"] += 1
            if "skip" in q:
                counts[q["skip"]] += 1
                continue
            flags = c["flags"]
            gain = -c["observed_sign"]
            key = "".join(a for a in "AB" if a in flags) or "neither"
            votes[key].update(n=1, net=gain)
            p, r = "P" in flags, q["property"]
            ledger.append([w["origin"], k, flags, r, clean, gain])
            tags = ["all", "late" if late else "early", *list(periods(w))[1:]]
            if clean:
                tags.append("clean")
            for tag in tags:
                votes[tag].update(
                    n=1,
                    actions=int(p),
                    net=p * gain,
                    property=r * gain,
                    both=(p and r) * gain,
                    only_chain=(p and not r) * gain,
                    only_property=(r and not p) * gain,
                )
    return {"counts": counts, "votes": votes, "ledger": ledger}
