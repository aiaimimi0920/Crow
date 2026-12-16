"""Paired half-year forecast tests using an observable deposit term spread."""

from collections import defaultdict
from datetime import date, timedelta
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def rates(records, issue):
    cutoff = date.fromisoformat(issue) - timedelta(days=1)

    def latest(d):
        return max(
            (r for r in records if r["public_by"] <= str(d)),
            key=lambda r: r["public_by"],
        )

    old, now = latest(add_months(cutoff, -6)), latest(cutoff)
    changes = [x - y for x, y in zip(now["bp"], old["bp"], strict=True)]
    return {"from": old["public_by"], "to": now["public_by"], "changes": changes}


def flags(changes):
    short, mid, long = changes
    return (
        ("P" if long < min(0, short) else "")
        + ("B" if long < 0 else "")
        + ("C" if mid < min(0, short) else "")
        + "D"
    )


def recovering(ticks):
    if len(ticks) != 6:
        raise ValueError("two quarters required")
    upper = prod(2 * x + 1 for x in ticks[:3])
    return upper < min(2000**3, prod(2 * x - 1 for x in ticks[3:]))


def available(cal, dates, issued, keys):
    eligible = set(keys)
    for d in dates:
        if d < min(cal):
            return set()
        if str(cal[d][0]) > issued:
            raise ValueError("unreleased prices")
        eligible.intersection_update(cal[d][1])
    return eligible


def replay(g, cal, records, lag):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, i) for i in range(-5, 1)]
        eligible = available(cal, dates, w["issued_on"], w["cities"])
        curve = rates(records, w["issued_on"])
        tag = flags(curve["changes"])
        rows = {}
        cells = {}
        for k, c in w["cities"].items():
            if (
                k in eligible
                and c["forecast_sign"]["A"] == -1
                and recovering([cal[d][1][k] for d in dates])
            ):
                rows[k] = {"actions": tag, "deposit": curve["to"]}
            cells[k] = apply(c, rows.get(k))
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": cells,
                "rows": rows,
                "curve": curve,
                "missing": sorted(w["cities"].keys() - eligible),
            }
        )
    return tape


def summarize(rows):
    return {
        "n": len(rows),
        "months": len({r["origin"] for r in rows}),
        "net": sum(r["net"] for r in rows),
        "delta_sum_pp": fsum(r["delta"] for r in rows),
    }


def episodes(ledger):
    by = defaultdict(list)
    for r in ledger:
        if "P" in r["actions"]:
            by[r["deposit"]].append(r)
    events = {t: summarize(rows) for t, rows in by.items()}
    active = [r for rows in by.values() for r in rows]
    return {
        "events": events,
        "drop": sum(r["net"] for r in active)
        - max([0, *(e["net"] for e in events.values())]),
        "early": summarize([r for r in active if r["origin"][:7] < "2019-10"]),
        "late": summarize([r for r in active if r["origin"][:7] >= "2019-10"]),
    }


def passes(episode, audit, scores):
    return (
        all(
            scores["P"]["hits"] > scores[a]["hits"]
            and scores["P"]["mae_pp"] <= scores[a]["mae_pp"]
            for a in "BCD"
        )
        and min(episode["drop"], audit["P"]["spaced"], audit["P"]["drop_year"]) > 0
        and all(
            episode[k]["net"] >= 0 and episode[k]["delta_sum_pp"] <= 0
            for k in ("early", "late")
        )
    )
