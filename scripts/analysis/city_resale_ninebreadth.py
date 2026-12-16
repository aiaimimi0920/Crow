"""Market-wide price and forecast agreement under two distinct volume definitions."""

from collections import Counter
from datetime import date
from math import comb

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_nineturn import broad
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def book(reports):
    out = []
    for r in reports:
        if r["status"] != "candidate":
            continue
        ready = max(
            r[k] for k in ("visible", "issued", "created", "modified", "date", "linked")
        )
        m = date.fromisoformat(r["issued"]).replace(day=1)
        if r["month"] != m.month:
            m = add_months(m, -1)
        if r["month"] != m.month:
            raise ValueError("unresolved observation month")
        rates = {
            k: v
            for k, (_, _, area, _, v) in r["rows"].items()
            if area and area > 0 and v is not None
        }
        out.append((m, r["issued"], ready, r["id"], rates))
    return out


def pair(reports, issued):
    at = date.fromisoformat(issued)
    latest = {}
    for month, cover, ready, code, v in reports:
        if ready >= issued:
            continue
        row = (cover, ready, code, v)
        if month not in latest or row[:3] > latest[month][:3]:
            latest[month] = row
    if not latest:
        return None
    m = max(latest)
    a = latest.get(add_months(m, -1))
    b = latest[m]
    if (
        not a
        or m < add_months(at.replace(day=1), -1)
        or (at - date.fromisoformat(b[0])).days > 35
    ):
        return None
    keys = a[-1].keys() & b[-1].keys()
    if len(keys) < 5:
        return None
    falls = sorted(k for k in keys if a[-1][k] < 0 and b[-1][k] < 0)
    return {
        "source": "boc",
        "ids": [a[2], b[2]],
        "common": sorted(keys),
        "falls": falls,
        "down": len(falls) * 2 > len(keys),
    }


def flags(price, calls, down):
    return "".join(
        a
        for a, ok in zip(
            "PBCD",
            (price and calls and down, price and down, price and calls, calls and down),
            strict=True,
        )
        if ok
    )


def replay(g, stage, cal, reports, prior):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        months = history(cal, w, 2 if stage == "initial" else 1)
        if t[:4] < "2020":
            info = pair(reports, w["issued_on"])
        else:
            wave = prior["waves"].get(t)
            info = None
            if wave and len(wave["ids"]) == 4:
                info = {
                    "source": "nine" if t[:4] < "2022" else "later",
                    "ids": wave["ids"],
                    "down": wave["sign"] < 0,
                }
        rows = {}
        if info:
            ticks = {k: [cal[m][1][k] for m in months] for k in w["cities"]}
            price = broad(ticks, g["groups"]) == [1, 1]
            bull = {
                k
                for k, c in w["cities"].items()
                if direction(c["forecast_pct"]["A"]) == 1
            }
            calls = all(
                2 * len(bull.intersection(g["groups"][j])) > len(g["groups"][j])
                for j in ("joint", "market16")
            )
            info.update(
                price=price, calls=calls, actions=flags(price, calls, info["down"])
            )
            rows = dict.fromkeys(sorted(bull), info)
        cells = {
            k: apply(c, rows[k] if k in rows and info["actions"] else None)
            for k, c in w["cities"].items()
        }
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "wave": info}
        )
    return tape


def timing(pairs):
    """Count all equally sized subsets without visiting billions of assignments."""
    selected = [gain for on, gain in pairs if on]
    n = len(selected)
    net = sum(selected)
    distributions = [Counter() for _ in range(n + 1)]
    distributions[0][0] = 1
    for i, (_, gain) in enumerate(pairs, 1):
        for size in range(min(i, n), 0, -1):
            for value, count in distributions[size - 1].items():
                distributions[size][value + gain] += count
    total = comb(len(pairs), n)
    if distributions[n].total() != total:
        raise ValueError("lost monthly assignments")
    return {
        "n": n,
        "net": net,
        "drop": net - max(selected, default=0),
        "total": total,
        "at_least": sum(count for v, count in distributions[n].items() if v >= net),
    }


def audit(z, tape, prior):
    z["waves"] = {w["origin"]: w["wave"] for w in tape if w["wave"]}
    for key, v in z["signal"].items():
        ledger = z["audit"][key]["ledger"]
        old = prior["audit"][key]["ledger"]
        if {(r["origin"], r["city"]) for r in old if "P" in r["actions"]} != {
            (r["origin"], r["city"])
            for r in ledger
            if r["source"] != "boc" and "B" in r["actions"]
        }:
            raise ValueError("changed price breadth comparison")
        for src in ("boc", "nine", "later"):
            totals = {
                t: sum(r["net"] for r in ledger if r["origin"] == t)
                for t, w in z["waves"].items()
                if w["source"] == src and "C" in w["actions"]
            }
            selected = [r for r in ledger if r["source"] == src and "P" in r["actions"]]
            q = v[src] = {
                "months": totals,
                "calls": len(selected),
                "delta": sum(r["delta"] for r in selected),
                **timing(
                    [
                        ("P" in z["waves"][t]["actions"], net)
                        for t, net in totals.items()
                    ]
                ),
            }
            z["checks"][key + "_" + src] = q["net"] > 0 and q["delta"] <= 0
        z["checks"][key + "_drop"] = sum(
            v[s]["net"] for s in ("boc", "nine", "later")
        ) > max(
            (
                gain
                for s in ("boc", "nine", "later")
                for t, gain in v[s]["months"].items()
                if "P" in z["waves"][t]["actions"]
            ),
            default=0,
        )
