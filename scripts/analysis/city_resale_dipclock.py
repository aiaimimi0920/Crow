"""Cross the signing interval without reusing stale turnover or settlement fields."""

from datetime import date
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bankedge import between
from .city_resale_citybank import quotes
from .city_resale_citybank_source import LARGE
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure, qualifies
from .city_resale_whmix import month


def market(days, prices, left, right):
    section = between(days, prices, left, right)
    if not section:
        return None

    def totals(bounds):
        span = [d for d in days if bounds[0] <= d <= bounds[1]]
        if len(span) != section["n"]:
            raise ValueError("incomplete exchange calendar")
        return [
            sum(direction(median(prices[k][d] for k in group) - 1) for d in span)
            for group in (LARGE, section["votes"])
        ]

    return {key: totals(section[key]) for key in ("old", "new")} | {
        "days": section["n"]
    }


def arrivals(left, t, k, activity):
    seen, weekly, monthly, states, books = activity
    visible = seen[t].get(k, {})
    fresh = {}
    for source, up in visible.items():
        if source == "weekly":
            r = weekly[t[:7]]
            by = max(
                r[key]
                for key in (
                    "date",
                    "issued",
                    "linked",
                    "visible",
                    "created",
                    "modified",
                )
            )
            value = r["rows"][k][3] > 0
        elif source == "monthly":
            r = monthly[month(t, -2)]
            by = r["ready"]
            if not r["complete"]:
                raise ValueError("incomplete report")
            value = r["cities"][k]["mom"] > 0
        elif source == "district":
            r = states[t][k]
            if r["source"] != "used":
                raise ValueError("unexpected district status")
            m = date.fromisoformat(r["month"] + "-01")
            by = str(max(books[k][i]["by"] for i in (m, add_months(m, -1))))
            value = r["up"]
        elif source in ("registration", "contract"):
            continue
        else:
            raise ValueError("unexpected source")
        if by >= t or value != up:
            raise ValueError("late or changed turnover")
        if left < by:
            fresh[source] = [by, up]
    return {"visible": sorted(visible), "fresh": fresh}


def decide(signal, fresh):
    return (
        ("P" if signal and min(signal["new"]) > 0 else "")
        + "B"
        + ("C" if signal and min(signal["old"]) > 0 else "")
        + ("D" if fresh and all(v for _, v in fresh.values()) else "")
    )


def prepare(tapes, parent, banks, activity):
    prices = quotes(banks)
    prior = {
        (r["origin"], r["city"]): r["actions"]
        for g in GROUPS
        for r in parent["revision"][g]["ledger"]
    }
    moves = {}
    for (s, left, _), (t, right, cells) in zip(
        tapes["revision"][:-1], tapes["initial"][1:], strict=True
    ):
        if month(s, 1) != t[:7] or t != right or left >= right:
            raise ValueError("unmatched issues")
        signal = market(banks["days"], prices, left, right)
        batch = moves[t] = {}
        for k, r in cells.items():
            a = prior.get((s, k))
            if not a or r["R"] >= 0:
                continue
            if direction(-r["R"] / 2) != 1:
                raise ValueError("lost coverage")
            q = arrivals(left, t, k, activity)
            batch[k] = {
                **q,
                "source": s,
                "left": left,
                "market": signal,
                "prior": a,
                "actions": decide(signal, q["fresh"]),
            }
    return moves


def replay(panel, old, cal, parent, banks, activity):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    moves = prepare(tapes, parent, banks, activity)
    tape = tapes["initial"]
    g = panel["initial"]
    targets = labels(g["windows"], cal)
    rows = ledger(tape, moves, targets)
    result = {"checks": {"independent": False}}
    for key in GROUPS:
        ref = parent["initial"][key]
        members = g["groups"][key]
        batch = [r for r in rows if r["city"] in members]
        if {(r["origin"], r["city"]): r["prior"] for r in batch} != {
            (r["origin"], r["city"]): r["actions"] for r in ref["ledger"]
        }:
            raise ValueError("changed carry cohort")
        out = result[key] = {"ledger": batch}
        for mode in "PBC":
            selected = [r for r in batch if mode in r["prior"]]
            z = out[mode] = {
                "audit": {a: pressure(selected, a, tape[-5][0]) for a in "PBCD"}
            }
            for tag, i in (("all", 0 if key == "primary" else 19), ("recent", -70)):
                keep = [r for r in selected if r["origin"] >= tape[i][0]]
                z[tag] = evaluate(tape[i:], members, targets, keep)
                scores = z[tag]["scores"]
                base = ref[tag]["scores"]
                if scores["B"] != base[mode] or any(
                    scores[a] != base[a] for a in "JAR"
                ):
                    raise ValueError("different comparison")
        result["checks"][key] = qualifies(out["P"], "P") and all(
            s["P"]["hits"] > s[a]["hits"]
            and s["P"]["mae"] <= s[a]["mae"]
            and s["P"]["coverage"] >= s[a]["coverage"]
            for s in (out["P"][tag]["scores"] for tag in ("all", "recent"))
            for a in "BC"
        )
    return {"initial": result}
