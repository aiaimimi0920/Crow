"""When the anchor and final vote trade sides on consecutive releases."""

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_originclock import signal
from .city_resale_originpulse import source
from .city_resale_origintrace import apply
from .city_resale_streaktrace import LAYERS
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def choose(prev, now):
    h = now["A"]
    if h * prev["A"] != -1 or h * now["N"] != -1:
        return ""
    actions = "PB" if prev["N"] == h else "B"
    if all(now[k] == h for k in "UXZBLA"):
        actions += "C"
    if now["U"] == -h and all(now[k] == h for k in "XZBLA"):
        actions += "D"
    return actions


def explain(panel, indices, reports, stage, i, k):
    w = panel[stage]["windows"][i]
    p = indices[stage][w["origin"], k]
    row = {"signs": [p[a] for a in LAYERS]}
    if stage != "initial" or i <= 19:
        return row
    earlier = panel["revision"]["windows"][i - 1]
    match(w, earlier)
    t = earlier["origin"]
    anchor = indices["initial"][t, k]["N"]
    votes, day = signal(reports, w)
    reason = source(p, indices["revision"][t, k], anchor, votes)
    row.update(
        reason=reason, first=anchor, earlier=earlier["issued_on"], day=day, votes=votes
    )
    return row


def replay(panel, cal, stage, indices, reports):
    g = panel[stage]
    tape = []
    prev = {}
    for i, w in enumerate(g["windows"]):
        history(cal, w, 2 if stage == "initial" else 1)
        rows = {}
        if i >= 19:
            current = {k: indices[stage][w["origin"], k] for k in w["cities"]}
            if prev:
                if (
                    str(add_months(date.fromisoformat(tape[-1]["origin"]), 1))
                    != w["origin"]
                    or tape[-1]["issued_on"] >= w["issued_on"]
                ):
                    raise ValueError("nonconsecutive signatures")
                for k, now in current.items():
                    flags = choose(prev[k], now)
                    if flags:
                        rows[k] = {
                            "actions": flags,
                            "month": w["reference_month"],
                            "path": [
                                explain(panel, indices, reports, stage, j, k)
                                for j in (i - 1, i)
                            ],
                        }
            prev = current
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def exclusion(trace):
    cases = set()
    dates = set()
    for z in trace.values():
        for key in ("primary", "other48", "market16"):
            for r in z["audit"][key]["ledger"]:
                if "C" not in r["actions"]:
                    continue
                t = date.fromisoformat(r["origin"])
                m = add_months(t, -2 if r["issued"] == r["origin"] else -1)
                cases.add((str(m)[:7], r["city"]))
                dates.update(str(add_months(t, i)) for i in range(-5, 6))
    return cases, dates


def analyze(seq, ledger, keys, cases, dates):
    entries = [r for r in ledger if r["origin"] not in dates]
    n = len(keys) * sum(w["origin"] not in dates for w in seq)
    if not n:
        raise ValueError("no periods outside discovery")
    ref = {}
    for a in "PBCD":
        q = summarize(entries, a)
        q["mae_change"] = q["delta"] / n
        rest = [
            r
            for r in ledger
            if (r["month"], r["city"]) not in cases and a in r["actions"]
        ]
        ref[a] = {
            "outside": q,
            "outside_print": [len(rest), sum(r["net"] for r in rest)],
        }
    last = {}
    spaced = []
    for r in ledger:
        t = date.fromisoformat(r["origin"])
        k = r["city"]
        if "P" in r["actions"] and (k not in last or t >= add_months(last[k], 6)):
            spaced.append(r)
            last[k] = t
    return {"n": n, "results": ref, "spaced": summarize(spaced, "P")}
