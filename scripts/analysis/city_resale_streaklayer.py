"""Crossing inside the forecast chain and paired whole-month influence checks."""

from collections import defaultdict
from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_streaklease import additions
from .city_resale_votetwin import CLOCK

STEPS = "NUXZBL"


def vote(before, now, base):
    switch = before["A"] * now["A"] < 0
    a, b = ["".join(j for j in STEPS + "J" if v[j] * v["A"] < 0) for v in (before, now)]
    shared = "".join(j for j in a if switch and j in b)
    broad = switch and a.rstrip("J") and b.rstrip("J")
    flags = (
        "PBCD"
        if base
        else (
            ("P" if shared.rstrip("J") else "")
            + ("C" if broad else "")
            + ("D" if "J" in shared else "")
        )
    )
    return {"actions": flags, "crossed": shared, "opposition": [a, b]}


def replay(g, cal, stage, indices, base):
    tape = []
    for i, w in enumerate(g["windows"]):
        history(cal, w, 2 if stage == "initial" else 1)
        rows = {}
        t = w["origin"]
        if i >= 20:
            prev = g["windows"][i - 1]
            old = prev["origin"]
            if (
                str(add_months(date.fromisoformat(old), 1)) != t
                or prev["issued_on"] >= w["issued_on"]
            ):
                raise ValueError("nonconsecutive signatures")
            for k in w["cities"]:
                active = "D" in base.get(t, {}).get(k, {}).get("actions", "")
                row = vote(indices[old, k], indices[t, k], active)
                if row["actions"]:
                    rows[k] = {**row, "month": w["reference_month"]}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def excluded(doc):
    first = set(doc["excluded"][1])
    full = first.copy()
    for z in doc["publication_proxy"].values():
        for t, rows in z["rows"].items():
            if any("D" in r["actions"] for r in rows.values()):
                full.update(
                    str(add_months(date.fromisoformat(t), i)) for i in range(-5, 6)
                )
    return first, full


def total(rows):
    return {
        "n": len(rows),
        "net": sum(r["net"] for r in rows),
        "adverse": sum(r["adverse"] for r in rows),
        "delta": fsum(r["delta"] for r in rows),
    }


def deletion(months, width, rows, size):
    if not 0 < width < len(months) or len(set(months)) != len(months):
        raise ValueError("invalid block calendar")
    calendar = months + months[: width - 1]
    least = []
    worst = []
    for i in range(len(months)):
        removed = set(calendar[i : i + width])
        summary = total([r for r in rows if r["origin"] not in removed])
        least.append(summary["net"])
        worst.append(summary["delta"] / (size * (len(months) - width)))
    return {
        "min_net": min(least),
        "max_mae_change": max(worst),
        "positive": sum(v > 0 for v in least),
        "blocks": len(months),
    }


def parent_rows(rows, against):
    return [
        r
        for r in rows
        if "D" in r["actions"] and (against == "A" or "B" not in r["actions"])
    ]


def inspect(seq, keys, rows, old, exclusions):
    changes = additions(seq, rows)
    for a, r in changes.items():
        new = [x for x in rows if a in x["actions"] and "B" not in x["actions"]]
        r["purged"] = [
            total([x for x in new if x["origin"] not in dates]) for dates in exclusions
        ]
    months = [w["origin"] for w in seq]
    return {
        "added": changes,
        "layer": {
            j: total([x for x in rows if j in x["crossed"]]) for j in STEPS + "J"
        },
        "stability": {
            ref: {
                str(width): deletion(months, width, parent_rows(old, ref), len(keys))
                for width in (12, 24)
            }
            for ref in ("A", "alarm")
        },
    }


def earliest(parent, group, ref):
    pairs = defaultdict(list)
    for z in parent.values():
        for r in parent_rows(z["audit"][group]["ledger"], ref):
            pairs[r["month"], r["city"]].append(r)
    return total([min(rows, key=lambda x: x["issued"]) for rows in pairs.values()])
