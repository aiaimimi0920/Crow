"""Match dated month-to-date areas without backfilling later releases or repairs."""

from collections import defaultdict
from datetime import date, timedelta
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def order(r):
    return r["end"], r["ready"], r["code"]


def check(r, old, k, annual):
    total, _, week, *_ = r["cities"][k]
    flags = []
    if total <= 0:
        flags.append("empty")
    if int(r["end"][8:]) >= 7 and total + 1 < week:
        flags.append("under_week")
    out = {"reject": flags, "prev": None, "extra": []}
    if not old or k not in old["cities"]:
        return out
    a, b = old["code"], r["code"]
    change = total - old["cities"][k][0]
    year = 10 * (annual[b][k] - annual[a][k])
    out.update(
        prev=a,
        month_gap=change - week,
        year_gap=year - week,
        both_down=change < 0 and year < 0,
    )
    adjacent = (date.fromisoformat(r["end"]) - date.fromisoformat(old["end"])).days == 7
    for name, value, limit in (("month", change, 1), ("year", year, 10)):
        if value - week < -limit:
            flags.append(name)
        elif adjacent and value - week > limit:
            out["extra"].append(name)
    return out


def inspect(reports, annual):
    result = {}
    for r in reports:
        prev = max(
            (
                q
                for q in reports
                if q["vendor"] == r["vendor"]
                and q["end"][:7] == r["end"][:7]
                and q["end"] < r["end"]
                and q["ready"] < r["ready"]
            ),
            key=order,
            default=None,
        )
        result[r["code"]] = {k: check(r, prev, k, annual) for k in r["cities"]}
    for cells in result.values():
        for k, r in cells.items():
            r["prev_failed"] = bool(r["prev"] and result[r["prev"]][k]["reject"])
    return result


def editions(reports, t, issue):
    v = date.fromisoformat(t).replace(day=1)
    old, now = (str(add_months(v, j))[:7] for j in (-2, -1))
    seen = [r for r in reports if r["ready"] < issue and int(r["end"][8:]) >= 14]
    b = max((r for r in seen if r["end"][:7] == now), key=order, default=None)
    if not b:
        return None, None
    d = int(b["end"][8:])
    options = [
        r
        for r in seen
        if r["vendor"] == b["vendor"]
        and r["end"][:7] == old
        and abs(int(r["end"][8:]) - d) <= 7
    ]
    if not options:
        return None, b
    closing = min(
        (r["end"] for r in options), key=lambda day: (abs(int(day[8:]) - d), day)
    )
    return max((r for r in options if r["end"] == closing), key=order), b


def proposal(old, new, h, tick, clean):
    a, d, y0 = old
    b, e, y = new
    diff = 2 * (b * d - a * e)
    rate = int(diff > d + e) - int(diff < -d - e)
    trend = int(y - y0 > 1) - int(y0 - y > 1)
    raw = h * rate < 0
    relative = h * trend < 0
    flags = (
        clean and raw and relative,
        clean and raw,
        clean and relative,
        raw and relative,
    )
    act = "".join(
        a for a, yes in zip("PBCD", flags, strict=True) if yes and (tick - 1000) * h > 0
    )
    return {
        "actions": act,
        "daily": rate,
        "trend": trend,
        "yoy": y,
        "clean": clean,
        "tick": tick,
    }


def replay(panel, stage, cal, reports, checks):
    tape = []
    for i, w in enumerate(panel[stage]["windows"]):
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        a, b = editions(reports, w["origin"], w["issued_on"])
        rows = {}
        batch = None
        if b:
            if not i:
                raise ValueError("missing prior call")
            prev = panel["revision"]["windows"][i - 1]
            match(panel["initial"]["windows"][i], prev)
            fresh = (
                str(date.fromisoformat(b["end"]) - timedelta(days=6))
                > prev["issued_on"]
            )
            batch = {"old": a and a["code"], "now": b["code"], "fresh": fresh}
        if a:
            for k, v in a["cities"].items():
                h = w["cities"][k]["forecast_sign"]["A"]
                if (
                    not h
                    or h != prev["cities"][k]["forecast_sign"]["A"]
                    or k not in b["cities"]
                ):
                    continue
                x = b["cities"][k]
                if min(x[0], v[0]) <= 0:
                    continue
                old = (v[0], int(a["end"][8:]), v[1])
                now = (x[0], int(b["end"][8:]), x[1])
                valid = not any(checks[r["code"]][k]["reject"] for r in (a, b))
                rows[k] = proposal(old, now, h, cal[m][1][k], valid)
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "batch": batch}
        )
    return tape


def matched(rows):
    by = defaultdict(list)
    for r in rows:
        if r["clean"]:
            by[r["origin"]].append(r)
    pairs = []
    for subset in by.values():
        selected = [
            int(r["net"] == 1 and r["previous"] == r["h"])
            for r in subset
            if "P" in r["actions"]
        ]
        others = [
            int(r["net"] == 1 and r["previous"] == r["h"])
            for r in subset
            if "P" not in r["actions"]
        ]
        if selected and others:
            pairs.append(mean(selected) - mean(others))
    return {"months": len(pairs), "new_error_gap": mean(pairs) if pairs else None}


def exposure(older, checks):
    out = []
    for t, batch in older.items():
        for k, r in batch.items():
            if r["source"] != "GJ":
                continue
            codes = [code for code in r["codes"] if checks[code][k]["reject"]]
            if codes:
                out.append([t, k, codes, r["actions"]])
    return out
