"""Deduplicate tightening news and wait for one fully exposed price month."""

from collections import defaultdict
from datetime import date, timedelta
from math import prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_pmi_once import prices
from .city_resale_crest import YEAR, market_limit
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def merge(early, later, papers):
    events = defaultdict(dict)
    duplicate = set()

    def insert(k, ready, source):
        m = add_months(date.fromisoformat(ready).replace(day=1), 1)
        if k in events[m]:
            raise ValueError("two actions for the same price month")
        events[m][k] = (ready, source)

    for k, recs in early.items():
        for r in recs:
            if r["sign"] < 0:
                insert(k, r["ready"], "early")
    for group in ("events", "incomplete"):
        for k, recs in later[group].items():
            for r in recs:
                if k in papers and r["day"] in (
                    papers[k]["announced"],
                    papers[k]["edition"],
                ):
                    if k in duplicate or papers[k]["ready"] > r["ready"]:
                        raise ValueError("ambiguous newspaper match")
                    duplicate.add(k)
                elif group == "events":
                    insert(k, r["ready"], "later")
    if papers.keys() != duplicate:
        raise ValueError("unmatched newspaper evidence")
    for k, r in papers.items():
        insert(k, r["ready"], "paper")
    if sum(map(len, events.values())) != 23:
        raise ValueError("changed event set")
    return events


def decide(bull, hot, prior, before, now, tick):
    if not bull or not hot:
        return ""
    return (
        ("P" if now < min(0, before) else "")
        + ("B" if tick < 1000 else "")
        + "C"
        + ("D" if before < min(0, prior) else "")
    )


def signal(k, ready, source, m, at, cal, own, peers, forecast):
    cutoff = date.fromisoformat(ready) - timedelta(days=1)
    last = max(q for q, (day, _) in cal.items() if day <= cutoff)
    limit = market_limit(peers, last, str(cutoff))
    if limit is None or cal[m][0] > at or last >= m or ready >= str(at):
        raise ValueError("unobservable event prices")
    hot = prod(prices(own, last, k, 12, str(cutoff))) - YEAR > limit

    def spread(q):
        return 2 * cal[q][1][k] - int(
            2 * median(r[0] for r in peers[q]["ticks"].values())
        )

    gap = [spread(q) for q in (add_months(last, -1), last, m)]
    tick = cal[m][1][k]
    bull = direction(forecast) == 1
    return {
        "ready": ready,
        "source": source,
        "last": str(last)[:7],
        "gap": gap,
        "tick": tick,
        "hot": hot,
        "bull": bull,
        "actions": decide(bull, hot, *gap, tick),
    }


def replay(g, stage, cal, books, events):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        for k, (ready, src) in events.get(m, {}).items():
            pair = books if k in g["groups"]["joint"] else books[::-1]
            rows[k] = signal(
                k,
                ready,
                src,
                m,
                date.fromisoformat(w["issued_on"]),
                cal,
                *pair,
                w["cities"][k]["forecast_pct"]["A"],
            )
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    if sum(len(w["rows"]) for w in tape) != 23:
        raise ValueError("missing or repeated price observations")
    return tape


def audit(tape):
    def stats(sources):
        rows = [
            (r, -w["cities"][k]["observed_sign"])
            for w in tape
            for k, r in w["rows"].items()
            if r["source"] in sources
        ]
        return {
            "n": len(rows),
            "hot": sum(r["hot"] for r, _ in rows),
            "bull": sum(r["bull"] for r, _ in rows),
            "recoverable": sum(r["bull"] and n == 1 for r, n in rows),
            "arms": {
                a: [
                    sum(a in r["actions"] for r, _ in rows),
                    sum(n for r, n in rows if a in r["actions"]),
                ]
                for a in "PBCD"
            },
        }

    return {
        "early": stats({"early"}),
        "later": stats({"later", "paper"}),
        "other": stats({"later"}),
        "paper": stats({"paper"}),
    }
