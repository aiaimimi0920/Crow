"""Match a released month-to-date observation with the next, non-overlapping week."""

from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def calendar(editions, flow, wow, monthly):
    reports = []
    for r in editions:
        if r["source"] != "GJ":
            continue
        code = r["code"]
        end = date.fromisoformat(r["end"])
        if (
            end.weekday() != 4
            or r["end"] > r["ready"]
            or flow[code].keys() != monthly[code].keys()
        ):
            raise ValueError("unmatched Friday reports")
        cities = {
            k: [*monthly[code][k], v[0], v[1], wow[code][k]]
            for k, v in flow[code].items()
        }
        reports.append(
            {
                "code": code,
                "end": r["end"],
                "ready": r["ready"],
                "vendor": r["vendor"],
                "cities": cities,
            }
        )
    return reports


def select(reports, early, origin):
    first = add_months(date.fromisoformat(origin).replace(day=1), -1)
    if early[:7] != str(first)[:7] or origin[8:] != "12":
        raise ValueError("wrong issue months")
    available = [
        r for r in reports if r["end"][:7] == early[:7] and r["ready"] < origin
    ]
    out = {"status": "missing", "data": {}}
    if not available:
        return out
    last = max(available, key=lambda r: (r["end"], r["ready"], r["code"]))
    end = date.fromisoformat(last["end"])
    out.update(last=last["code"], fresh=str(end - timedelta(days=6)) > early)
    prior = end - timedelta(days=7)
    if prior < first:
        return dict(out, status="cross_month")
    if end.day < 14:
        return dict(out, status="short")
    prev = [
        r for r in available if r["end"] == str(prior) and r["vendor"] == last["vendor"]
    ]
    if not prev:
        return dict(out, status="missing_prior")
    old = max(prev, key=lambda r: (r["ready"], r["code"]))
    out.update(
        status="paired",
        old=old["code"],
        known=old["ready"] < early,
        conflicts={},
        missing=[],
    )
    for k, (cum, _, area, yoy, wow) in last["cities"].items():
        if k not in old["cities"] or min(cum, old["cities"][k][0]) <= 0:
            out["missing"].append(k)
            continue
        diff = cum - old["cities"][k][0] - area
        if abs(diff) > 1:
            out["conflicts"][k] = diff
        else:
            out["data"][k] = [old["cities"][k][1], yoy, wow]
    return out


def actions(h, tick, signals):
    before, week, change = signals
    end = h * week < 0 and h * change < 0
    price = h * (tick - 1000) > 0
    same = h * before > 0
    flags = (
        end and price and same,
        end and price,
        end and same,
        end and price and h * before < 0,
    )
    return "".join(a for a, ok in zip("PBCD", flags, strict=True) if ok)


def replay(panel, stage, cal, reports):
    tape = []
    for i, w in enumerate(panel[stage]["windows"]):
        t = w["origin"]
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        batch = None
        if i:
            prev = panel["revision"]["windows"][i - 1]
            initial = panel["initial"]["windows"][i]
            match(initial, prev)
            if t != initial["origin"]:
                raise ValueError("shifted origin")
            batch = select(reports, prev["issued_on"], t)
            for k, signals in batch["data"].items():
                h = w["cities"][k]["forecast_sign"]["A"]
                if not h or h != prev["cities"][k]["forecast_sign"]["A"]:
                    continue
                flags = actions(h, cal[m][1][k], signals) if batch["fresh"] else ""
                rows[k] = {
                    "actions": flags,
                    "fresh": batch["fresh"],
                    "signals": signals,
                    "tick": cal[m][1][k],
                }
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {**{q: w[q] for q in CLOCK}, "cities": cells, "rows": rows, "batch": batch}
        )
    return tape


def opportunity(rows):
    possible = [r for r in rows if r["net"] == 1]
    new = [r for r in possible if r["previous"] == r["h"]]
    return {
        "n": len(rows),
        "errors": len(possible),
        "from_right": len(new),
        "already_wrong": sum(r["previous"] == -r["h"] for r in possible),
        "caught": {a: sum(a in r["actions"] for r in new) for a in "PBCD"},
    }
