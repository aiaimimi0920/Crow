"""A province can borrow only previously settled, non-overlapping peer cohorts."""

from collections import Counter, defaultdict
from datetime import date
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_cashgeo import REGION
from .city_resale_cashlead import AREAS, clocks, stats
from .city_resale_cashplace import action
from .city_resale_flatfill import history
from .city_resale_yearmean import update


def signature(info):
    def code(r):
        if r["state"] != "ok":
            raise ValueError("unavailable peer signature")
        return "".join("1" if r[k] else "0" for k in ("saving", "slowing", "expanding"))

    return code(info["current"]) + code(info["prior"])


def settle(events, cal, at):
    # A pending record carries the issued J only, never the future price.
    done = []
    for event in events:
        t = date.fromisoformat(event["origin"]).replace(day=1)
        months = [add_months(t, j) for j in range(1, 7)]
        if months[-1] >= at.replace(day=1):
            continue
        ready = max(cal[m][0] for m in months)
        if ready >= at:
            continue
        gains = []
        errors = []
        for k, j in event["calls"].items():
            y = (prod(cal[m][1][k] for m in months) - 1000**6) / 1e16
            gains.append(-direction(y))
            errors.append(abs(-j / 2 - y) - abs(j - y))
        done.append(
            {**event, "ready": str(ready), "gain": mean(gains), "delta": mean(errors)}
        )
    return done


def vote(done, province, key):
    kept: dict[str, list] = defaultdict(list)
    for r in done:
        p = r["province"]
        if p == province or not r["key"].startswith(key):
            continue
        if kept[p] and add_months(
            date.fromisoformat(kept[p][-1]["origin"]), 6
        ) > date.fromisoformat(r["origin"]):
            continue
        kept[p].append(r)
    accepted = sum(
        mean(v["gain"] for v in rows) > 0 and mean(v["delta"] for v in rows) <= 0
        for rows in kept.values()
    )
    return {
        "n": len(kept),
        "accepted": accepted,
        "last": max((r["ready"] for rows in kept.values() for r in rows), default=None),
        "sources": {p: [v["origin"] for v in rows] for p, rows in kept.items()},
    }


def choices(old, votes):
    if old:
        return "PABCD"
    if not votes:
        return ""
    return "".join(
        a
        for a, k, n in (
            ("P", "now", 2),
            ("B", "now", 1),
            ("C", "both", 2),
            ("D", "local", 2),
        )
        if votes[k]["n"] == votes[k]["accepted"] >= n
    )


def replay(seq, cal, lag):
    tape: list[dict] = []
    events: list[dict] = []
    seen = set()
    for w in seq:
        history(cal, w, lag)
        if tape and w["issued_on"] <= tape[-1]["issued_on"]:
            raise ValueError("unsorted replay")
        info = clocks(w)
        pools: dict[str, dict] = defaultdict(dict)
        for k, c in w["cities"].items():
            if c["local"]:
                if (
                    c["forecast_pct"]["A"] != c["forecast_pct"]["J"]
                    or c["forecast_sign"]["J"] <= 0
                ):
                    raise ValueError("not a local candidate")
                pools[AREAS[k]][k] = c["forecast_pct"]["J"]
        done = settle(events, cal, date.fromisoformat(w["issued_on"])) if pools else []
        evidence = {}
        for p, calls in pools.items():
            key = signature(info[p])
            month = info[p]["current"]["month"]
            evidence[p] = {
                "key": key,
                "month": month,
                "now": vote(done, p, key[:3]),
                "both": vote(done, p, key),
                "local": vote(done, p, ""),
            }
            if (p, month) not in seen:
                events.append(
                    {
                        "province": p,
                        "month": month,
                        "origin": w["origin"],
                        "calls": calls,
                        "key": key,
                    }
                )
                seen.add((p, month))
        cells = {}
        for k, c in w["cities"].items():
            v = evidence[AREAS[k]] if c["local"] else None
            r = update(c, choices("A" in c["flags"], v))
            if r["forecast_pct"]["A"] != c["forecast_pct"]["A"]:
                raise ValueError("different pre-delay parent")
            cells[k] = {**r, "local": c["local"]}
        tape.append({**w, "cashpeer": evidence, "cities": cells})
    return tape


def ceiling(rows, size):
    gains: Counter[str] = Counter()
    for r in rows:
        gains[r["key"][:size]] += r["net"]
    return {"gain": dict(gains), "upper": sum(max(v, 0) for v in gains.values())}


def transport(rows):
    older = [r for r in rows if r["city"] not in REGION]
    result: dict[str, dict] = {}
    for n in (3, 6):
        base = ceiling(older, n)["gain"]
        out = result[str(n)] = {}
        for p in sorted(set(REGION.values())):
            z = ceiling([r for r in rows if r["province"] == p], n)
            best = max([0, *z["gain"].values()])
            out[p] = {
                "best": best,
                "old_net": {
                    k: base.get(k, 0)
                    for k, v in z["gain"].items()
                    if v == best and best > 0
                },
            }
    return result


def audit(seq, keys, cal):
    rows = []
    for w in seq:
        for k in keys:
            c = w["cities"][k]
            if not c["local"]:
                continue
            p = AREAS[k]
            info = w["cashpeer"][p]
            rows.append(
                {
                    **action(w, k, cal),
                    "province": p,
                    "month": info["month"],
                    "key": info["key"],
                    "flags": c["flags"],
                    "peers": info["now"]["n"],
                    "incremental": "P" in c["flags"],
                }
            )
    arms = {a: [r for r in rows if a in r["flags"]] for a in "PBCD"}
    return {
        "ledger": rows,
        "counts": dict(Counter(r["peers"] for r in rows)),
        "triple": ceiling(rows, 3),
        "six": ceiling(rows, 6),
        **{a: stats(v) for a, v in arms.items()},
    }
