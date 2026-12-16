"""Replay a second tightening cycle without pooling earlier policy episodes."""

from datetime import date
from statistics import mean

from .city_pmi_once import prices
from .city_resale_crest import market_limit
from .city_resale_edict import latest
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_twins import match, profile
from .city_resale_votetwin import CLOCK


def action(p, first):
    trigger = p["B"] != p["N"]
    flags = (trigger, p["D"] != p["N"], p["S"] != p["N"], trigger and first)
    return "".join(a for a, yes in zip("PBCD", flags, strict=True) if yes)


def decisions(books, groups, calls, m, at, active, used):
    rows = {}
    for name, own, peers in (("joint", *books), ("market16", *books[::-1])):
        members = groups[name]
        if not active.keys() & set(members):
            continue
        limit = market_limit(peers, m, at)
        if limit is None:
            raise ValueError("unavailable comparison year")
        year = {k: prices(own, m, k, 12, at) for k in members}
        for base in "AN":
            pool = {
                k: profile(calls[k][base], ticks, limit, active.get(k), None)
                for k, ticks in year.items()
            }
            for k, event in active.items():
                if k not in pool:
                    continue
                key = event["id"], base
                flags = action(pool[k]["p"], key not in used)
                row = rows.setdefault(k, {"edition": event["edition"]})
                row["actions" if base == "A" else "n_actions"] = flags
                if "P" in flags:
                    used.add(key)
                    row[base] = match(pool, k, strict=True)
    if rows.keys() != active.keys():
        raise ValueError("unmatched policy city")
    return rows


def replay(g, stage, cal, books, events):
    tape = []
    used = set()
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = w["issued_on"]
        active = {
            k: r
            for k, e in events.items()
            if (r := latest([e], date.fromisoformat(at), expanded=True))
        }
        calls = {k: c["forecast_pct"] for k, c in w["cities"].items()}
        rows = decisions(books, g["groups"], calls, m, at, active, used)
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows})
    return tape


def compare(tape, base, editions):
    ledger = []
    for w in tape:
        cells = w["cities"]
        for k, r in w["rows"].items():
            if base not in r:
                continue
            c = cells[k]
            y = c["observed_pct"]
            f = c["forecast_pct"][base]
            peers = [cells[j] for j in r[base]]
            ledger.append(
                {
                    "origin": w["origin"],
                    "city": k,
                    "edition": r["edition"],
                    "first": "D" in r["actions" if base == "A" else "n_actions"],
                    "net": -c["observed_sign"],
                    "delta": abs(y + f / 2) - abs(y - f),
                    "control": mean(-q["observed_sign"] for q in peers)
                    if peers
                    else None,
                    "gap": y - mean(q["observed_pct"] for q in peers)
                    if peers
                    else None,
                }
            )

    def stats(rows):
        matched = [r for r in rows if r["control"] is not None]
        return {
            "n": len(rows),
            "net": sum(r["net"] for r in rows),
            "delta": sum(r["delta"] for r in rows),
            "matched": len(matched),
            "control": sum(r["control"] for r in matched),
            "gap": mean(r["gap"] for r in matched) if matched else None,
        }

    batches = {d: stats([r for r in ledger if r["edition"] == d]) for d in editions}
    return {
        "ledger": ledger,
        "batches": batches,
        "drop": {d: stats([r for r in ledger if r["edition"] != d]) for d in editions},
        "first": stats([r for r in ledger if r["first"]]),
        "passed": all(
            r["matched"] == r["n"]
            and r["net"] > max(0, r["control"])
            and r["delta"] <= 0
            for r in batches.values()
        )
        and len(batches) == 2,
    }
