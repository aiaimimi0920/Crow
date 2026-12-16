"""Can completed local months beat the disclosure clock without a base effect?"""

from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_resale_gtv import quarter
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def local_books(book, other):
    histories = {"北京": book, "深圳": {}}
    for w in other:
        t = w["origin"]
        if "深圳" not in w["cities"]:
            continue
        if w["issued_on"] != t or t not in book:
            raise ValueError("unmatched contract issue")
        bounds = []
        for i, v in enumerate(w["cities"]["深圳"]["volume"]["volumes"][:2], 1):
            month = add_months(date.fromisoformat(t).replace(day=1), -i)
            if v and (
                v["last"] >= t
                or v["month"] != str(month)[:7]
                or not 0 < v["low"] <= v["high"]
            ):
                raise ValueError("wrong contract vintage")
            bounds.append([v["low"], v["high"]] if v else None)
        histories["深圳"][t] = {"units": bounds}
    return histories


def change(a, b):
    if not b:
        return None
    return int(a[0] > b[1]) - int(a[1] < b[0])


def evidence(months, m):
    now, prior, base = [quarter(months, add_months(m, -j)) for j in (0, 12, 24)]
    if not now or not prior:
        return None
    one, two = change(now, prior), change(now, base)
    return {
        "month": str(m)[:7],
        "now": now,
        "prior": prior,
        "base": base,
        "one": one,
        "two": two,
        "both": one if one == two else 0,
    }


def update(months, at, units):
    for i, bounds in enumerate(units, 1):
        m = add_months(at, -i)
        if bounds is None:
            months.pop(m, None)
        else:
            lo, hi = months.get(m, bounds)
            months[m] = [min(lo, bounds[0]), max(hi, bounds[1])]


def replay(g, histories, reports, lag):
    tape = []
    tables = {k: {} for k in histories}
    frozen = {}
    for i, w in enumerate(g["windows"]):
        t = w["origin"]
        events = {}
        if i >= lag:
            stamp = g["windows"][i - lag]["origin"]
            at = date.fromisoformat(stamp).replace(day=1)
            if stamp > w["issued_on"] or stamp[-2:] != "12":
                raise ValueError("unavailable monthly archive")
            for k, history in histories.items():
                if stamp not in history:
                    continue
                update(tables[k], at, history[stamp]["units"])
                for j in (1, 2):
                    m = add_months(at, -j)
                    info = evidence(tables[k], m)
                    if not info:
                        continue
                    if j == 1:
                        events.setdefault(k, {})["rolling"] = info
                    if m.month % 3 or (k, info["month"]) in frozen:
                        continue
                    frozen[k, info["month"]] = info
                    events.setdefault(k, {})["early"] = info
        for period, r in reports.items():
            if r["origin"] != t:
                continue
            m = f"{period[:4]}-{3 * int(period[-1]):02d}"
            for k in histories:
                if (k, m) in frozen:
                    events.setdefault(k, {})["late"] = frozen[k, m]
        rows = {}
        for k, r in events.items():
            h = w["cities"][k]["forecast_sign"]["A"]
            early = r.get("early", {})
            parts = [
                early.get("both", 0),
                early.get("one", 0),
                r.get("late", {}).get("both", 0),
                r.get("rolling", {}).get("both", 0),
            ]
            flags = "".join(a for a, s in zip("PBCD", parts, strict=True) if s * h < 0)
            if flags:
                rows[k] = {"actions": flags}
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "events": events,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def detail(tape, k):
    paired = {}
    half = []
    flip = []
    for w in tape:
        r = w["events"].get(k, {})
        if not r:
            continue
        c = w["cities"][k]
        actions = w["rows"].get(k, {}).get("actions", "")
        net = -c["forecast_sign"]["A"] * c["observed_sign"]
        if "D" in actions:
            x, y = c["forecast_pct"]["A"], c["observed_pct"]
            half.append(abs(x / 2 - y) - abs(x - y))
            flip.append(abs(-x / 2 - y) - abs(x - y))
        for tag, arms in (("early", "PB"), ("late", "C")):
            if tag not in r:
                continue
            s = r[tag]
            key = s["month"]
            if tag == "early":
                paired[key] = {"one": s["one"], "two": s["two"]}
            paired[key][tag] = w["origin"]
            paired[key].update({a: net if a in actions else 0 for a in arms})
    same = [r for r in paired.values() if "late" in r and r["two"] is not None]
    return {
        "quarters": paired,
        "timing": {a: sum(r[a] for r in same) for a in "PBC"},
        "matched": len(same),
        "rolling_n": len(half),
        "half_sum": fsum(half),
        "flip_sum": fsum(flip),
    }
