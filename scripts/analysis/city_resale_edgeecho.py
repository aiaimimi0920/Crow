"""Reconsider flips between adjacent signatures on exactly the same price release."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_edgecast import outside
from .city_resale_edgescale import changes
from .city_resale_flatfill import bounds, history
from .city_resale_loadbridge import adverse
from .city_resale_tailout import sample
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK
from .city_resale_yearmean import update


def flags(ticks):
    low, _, high = bounds(ticks)
    cancel = sum(ticks) == 3000 and min(ticks) < 1000
    return ("P" if cancel else "") + "B" + ("C" if low <= 0 <= high else "D")


def match(w, prev):
    if (
        w["issued_on"] <= prev["issued_on"]
        or w["reference_month"] != prev["reference_month"]
        or date.fromisoformat(w["origin"])
        != add_months(date.fromisoformat(prev["origin"]), 1)
    ):
        raise ValueError("not an earlier signature of this release")


def replay(panel, cal, stage):
    initial = stage == "initial"
    seq = []
    for i, w in enumerate(panel[stage]["windows"]):
        months = history(cal, w, 2 if initial else 1)
        ready = initial and i >= 19
        prior = {}
        if ready:
            prev = panel["revision"]["windows"][i - 1]
            match(w, prev)
            prior = {k: c["forecast_pct"] for k, c in prev["cities"].items()}
        cells = {}
        for k, r in w["cities"].items():
            f = r["forecast_pct"]
            old = prior.get(k)
            h = direction(f["A"])
            actions = ""
            if old and direction(old["A"]) * h < 0:
                actions = flags([cal[t][1][k] for t in months])
            c = update(r, "PABCD" if f["A"] != f["J"] else "")
            for a in actions:
                c["forecast_pct"][a] = -f["A"] / 2
                c["forecast_sign"][a] = -h
            if c["forecast_pct"]["A"] != f["A"] or any(
                direction(x) != c["forecast_sign"][a]
                for a, x in c["forecast_pct"].items()
            ):
                raise ValueError("different origin or coverage")
            contrast = None
            if actions:
                contrast = {
                    "actions": actions,
                    "first": next(
                        a for a in "NLJA" if direction(old[a]) != direction(f[a])
                    ),
                }
            cells[k] = dict(
                c,
                tailturn=contrast,
                previous=direction(old["A"]) if old else None,
                flags=actions,
            )
        seq.append({**{x: w[x] for x in CLOCK}, "cities": cells, "tail_ready": ready})
    return seq


def clean(origin):
    return outside(origin) and not "2018-01" <= origin[:7] <= "2018-12"


def targets(ticks):
    if len(ticks) != 7:
        raise ValueError("seven months required")
    middle = prod(ticks[1:-1])
    return (
        direction(ticks[0] * middle - 10**18),
        direction(middle - 10**15),
        direction(ticks[-1] * middle - 10**18),
    )


def contrast(seq, keys, cal):
    rows = []
    summary = {a: Counter() for a in "PBCD"}
    for window, k in ((v, k) for v in seq for k in keys if v["cities"][k]["flags"]):
        w = window["cities"][k]
        t = date.fromisoformat(window["origin"]).replace(day=1)
        ticks = [cal[add_months(t, j)][1][k] for j in range(7)]
        before, common, now = targets(ticks)
        h = w["forecast_sign"]["A"]
        if now != w["observed_sign"] or -h != w["previous"]:
            raise ValueError("different targets or signatures")
        first = w["tailturn"]["first"]
        f, y = w["forecast_pct"]["A"], w["observed_pct"]
        r = {
            "origin": window["origin"],
            "city": k,
            "actions": w["flags"],
            "issued": window["issued_on"],
            "adverse": adverse(ticks[1:], h),
            "delta": abs(-f / 2 - y) - abs(f - y),
        }
        r.update(
            h=h, net=-h * now, first=first, previous_truth=before, shared_truth=common
        )
        rows.append(r)
        for a in r["actions"]:
            z = summary[a]
            for label in (
                "same" if before == now else "different",
                "first_" + first,
                "shared_" + str(common),
            ):
                z[label + "_n"] += 1
                z[label + "_net"] += r["net"]
    return {
        "attribution": summary,
        "ledger": rows,
        **{a: summarize(rows, a) for a in "PBCD"},
    }


def study(seq, keys, cal, scale):
    result = contrast(seq, keys, cal)
    result["outside"] = sample(
        [w for w in seq if clean(w["origin"])],
        keys,
        [r for r in result["ledger"] if clean(r["origin"])],
    )
    if scale:
        lookup = {w["origin"]: w["cities"] for w in seq}
        rows = scale["ledger"]
        kept = [r for r in rows if lookup[r["origin"]][r["city"]]["previous"] == r["h"]]
        result["risk"] = {"base": scale["all"]["B"], "guard": changes(kept, "B")}
    return result
