"""Test a one-year stock crossing without mixing printed absorption units."""

from collections import Counter
from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update
from .city_reversal_metrics import paired


def compatible(values, source, numerator, denominator):
    stock, flow, months = values
    scale = {"BOC": 1, "GJ": 1000}[source]

    def inventory(h):
        return (2 * stock + h) * 200000 * denominator

    def product(h):
        return (2 * flow + h) * (2 * months + h) * scale * numerator

    return inventory(-1) <= product(1) and inventory(1) >= product(-1)


def valid(v, source):
    ratio = (13, 3) if source == "BOC" else (30, 1)
    return compatible(v, source, *ratio)


def diagnostics(editions):
    summary: dict[str, dict] = {}
    for name in ("BOC", "GJ"):
        counts: Counter = Counter()
        skipped: Counter = Counter()
        conflicts = []
        for r in editions:
            if r["source"] != name:
                continue
            counts["editions"] += 1
            skipped.update(r["skipped"].values())
            for k, values in r["cities"].items():
                counts["usable"] += 1
                counts["daily"] += compatible(values, name, 30, 1)
                counts["weekly"] += compatible(values, name, 13, 3)
                if not valid(values, name):
                    conflicts.append((r["code"], k))
        summary[name] = {
            "counts": dict(counts),
            "excluded": dict(skipped),
            "conflicts": conflicts,
        }
    return summary


def latest(editions, day):
    lo = str(add_months(day, -1))
    candidates = [
        r
        for r in editions
        if lo <= r["listed"] < str(day)
        and r["ready"] < str(day)
        and (
            "end" not in r
            or timedelta(0) <= day - date.fromisoformat(r["end"]) <= timedelta(days=14)
        )
    ]
    return max(
        candidates, key=lambda r: (r["cover"], r["ready"], r["code"]), default=None
    )


def comparable(old, now):
    return bool(old and now and all(old[a] == now[a] for a in ("source", "vendor")))


def decide(old, now, h, last, ok):
    if not h:
        return ""
    stock = h * (now[0] - old[0]) > 1
    long = h * (now[2] - 120) > 0
    crossed = long and h * (old[2] - 120) < 0
    moving = long and stock and h * (now[2] - old[2]) > 1
    choices = (
        ok and crossed and stock,
        ok and crossed,
        ok and moving,
        ok and moving and h * (last - 1000) < 0,
        crossed and stock,
    )
    return "".join(k for k, on in zip("PABCD", choices, strict=True) if on)


def replay(g, cal, lag, editions):
    tape = []
    for w in g["windows"]:
        t = date.fromisoformat(w["origin"])
        m = history(cal, w, lag)[-1]
        if t.day != 12 or w["issued_on"] < str(t):
            raise ValueError("unexpected publication window")
        old, now = (latest(editions, d) for d in (add_months(t, -3), t))
        paired_reports = comparable(old, now)
        cells = {}
        for k, c in w["cities"].items():
            proof = None
            flags = ""
            if paired_reports and k in old["cities"] and k in now["cities"]:
                a, b = old["cities"][k], now["cities"][k]
                name = now["source"]
                ok = valid(a, name) and valid(b, name)
                flags = decide(a, b, c["forecast_sign"]["J"], cal[m][1][k], ok)
                proof = {"source": name, "valid": ok, "old": a, "now": b}
            cells[k] = {**update(c, flags), "inventory": proof}
        tape.append(
            {
                **w,
                "cities": cells,
                "reports": [r["code"] if r else None for r in (old, now)],
            }
        )
    return tape


def audit(seq, members):
    rows = [
        (w["origin"], k, w["cities"][k])
        for w in seq
        for k in members
        if w["cities"][k]["inventory"]
    ]
    stats = {}
    for key in ("BOC", "GJ", "no_bs"):
        part = [
            c
            for _, k, c in rows
            if c["inventory"]["valid"]
            and (
                k not in ("北京", "深圳")
                if key == "no_bs"
                else c["inventory"]["source"] == key
            )
        ]
        stats[key] = {a: paired(part, a, "J") for a in "PABC"}
    return {
        "comparisons": len(rows),
        "valid": sum(c["inventory"]["valid"] for _, _, c in rows),
        "subsets": stats,
        "events": [
            [t, k, c["flags"], c["forecast_sign"]["J"], c["observed_sign"]]
            for t, k, c in rows
            if c["flags"]
        ],
    }
