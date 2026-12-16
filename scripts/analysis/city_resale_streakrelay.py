"""Same-target reversals and same-city transfer, kept separate from scoring A."""

from collections import defaultdict
from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_gtvhabit import random_subset
from .city_resale_loadbridge import adverse
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def crossed(prior, now):
    n, a = prior
    x, b = now
    return n * a < 0 and x * b < 0 and a * b < 0


def pair(c):
    f = c["forecast_sign"]
    return f["N"], f["A"]


def flags(b, cross, same):
    return (
        ("P" if b or cross else "")
        + ("B" if b else "")
        + ("C" if same else "")
        + ("D" if b or cross or same else "")
    )


def date_sets(previous):
    cases = set()
    dates = set()
    for z in previous["publication_proxy"].values():
        for t, rows in z["rows"].items():
            for k, r in rows.items():
                if "P" in r["actions"]:
                    cases.add((r["month"], k))
                    dates.update(
                        str(add_months(date.fromisoformat(t), i)) for i in range(-5, 6)
                    )
    return cases, dates, dates | set(previous["exclude"])


def select(panel, stage, cal, cross, alarm):
    tape = []
    for i, w in enumerate(panel[stage]["windows"]):
        history(cal, w, 2 if stage == "initial" else 1)
        rows = {}
        t = w["origin"]
        first = panel["initial"]["windows"][i]
        if stage == "revision" and (
            first["origin"] != t or first["issued_on"] >= w["issued_on"]
        ):
            raise ValueError("unavailable first call")
        if i >= 20:
            old = panel[stage]["windows"][i - 1]
            for k, c in w["cities"].items():
                b = "P" in alarm.get(t, {}).get(k, {}).get("actions", "")
                switch = crossed(pair(old["cities"][k]), pair(c))
                if switch != ("P" in cross.get(t, {}).get(k, {}).get("actions", "")):
                    raise ValueError("changed prior rule")
                same = stage == "revision" and crossed(
                    pair(first["cities"][k]), pair(c)
                )
                actions = flags(b, switch, same)
                if actions:
                    rows[k] = {"actions": actions, "month": w["reference_month"]}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def controls(ledger):
    groups = defaultdict(list)
    for r in ledger:
        if not r["net"] or "B" not in r["actions"]:
            raise ValueError("expected binary cross candidate")
        groups[r["origin"], r["h"]].append(r)
    batches = []
    for batch in groups.values():
        hits = sum(r["net"] > 0 for r in batch)
        batches.append(
            (hits, len(batch) - hits, sum("P" in r["actions"] for r in batch))
        )
    return random_subset(batches)


def breakdown(rows, exclude):
    cases, dates, full = exclude

    def totals(items):
        return {
            "n": len(items),
            "net": sum(r["net"] for r in items),
            "adverse": sum(r["adverse"] for r in items),
            "delta": fsum(r["delta"] for r in items),
        }

    return {
        "all": totals(rows),
        "other_print": totals(
            [r for r in rows if (r["month"], r["city"]) not in cases]
        ),
        "other_period": totals([r for r in rows if r["origin"] not in dates]),
        "both_purged": totals([r for r in rows if r["origin"] not in full]),
    }


def book(raw, stage, name):
    key = "results" if name == "joint" else "transfer"
    return raw[stage][key][name]["all"]["audit"]["ledger"]


def transfer(g, stage, cal, raw, name, exclude):
    first = book(raw, "initial", name)
    current = book(raw, stage, name)
    pool = "joint" if name == "market52" else name
    moves = {"prior": [], "same": []}
    previous = {}
    for w, (t, entries), (origin, initial) in zip(
        g["windows"][19:], current, first, strict=True
    ):
        if not (
            w["origin"] == t == origin
            and set(g["groups"][pool]) == entries.keys() == initial.keys()
        ):
            raise ValueError("different panel clock or membership")
        if previous:
            sources = {"prior": previous}
            if stage == "revision":
                sources["same"] = initial
            for tag, before in sources.items():
                for k, values in entries.items():
                    if not crossed(before[k], values):
                        continue
                    f = values[1]
                    m = date.fromisoformat(t).replace(day=1)
                    ticks = [cal[add_months(m, i)][1][k] for i in range(1, 7)]
                    y = w["cities"][k]["observed_pct"]
                    moves[tag].append(
                        {
                            "origin": t,
                            "month": w["reference_month"],
                            "city": k,
                            "prior": before[k],
                            "now": values,
                            "net": -direction(f) * direction(y),
                            "adverse": adverse(ticks, direction(f)),
                            "delta": abs(y + f / 2) - abs(y - f),
                        }
                    )
        previous = entries
    return {
        tag: {"ledger": rows, **breakdown(rows, exclude)} for tag, rows in moves.items()
    }
