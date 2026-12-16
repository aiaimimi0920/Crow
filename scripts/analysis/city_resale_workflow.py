"""As-of three-month daily resale activity, with explicit coverage and clocks."""

from collections import Counter
from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_registered_volume import CITIES, compare
from .city_resale_distill_score import separated
from .city_resale_flatfill import history
from .city_reversal_metrics import paired

ARMS = "WCBVAH"
DAY = timedelta(days=1)


def counts(start, end, days, notices, at):
    dates = [start + i * DAY for i in range((end - start).days + 1)]
    if any(d not in days or notices[str(d.year)]["public"] >= str(at) for d in dates):
        return None
    return {
        "C": len(dates),
        "B": sum(d.weekday() < 5 for d in dates),
        "W": sum(days[d] for d in dates),
    }


def slopes(periods):
    result = {}
    for key in "WCB":
        bands = [(p["low"], p["high"], p["days"][key]) for p in periods]
        x, y, z = bands
        result[key] = [compare([x], [y]), compare([y], [z])]
    return result


def window(records, at, lag, days, notices):
    start = at.replace(day=1)
    periods: list[dict] = []
    modes = set()
    for j in (-2, -1, 0):
        m = add_months(start, j - lag)
        rs = [r for r in records.get(m, ()) if r.public < at and not r.indexed]
        if not rs:
            return {"status": "gap", "month": str(m)[:7]}
        bounds = {(r.start, r.end) for r in rs}
        if len(bounds) != 1:
            raise ValueError("incompatible periods")
        a, b = bounds.pop()
        if (a, b) == (m, add_months(m, 1) - DAY):
            modes.add("calendar")
        elif (a, b) == (add_months(m, -1).replace(day=26), m.replace(day=25)):
            modes.add("cut25")
        else:
            return {"status": "invalid_period"}
        if len(modes) > 1 or (periods and periods[-1]["end"] != str(a - DAY)):
            return {"status": "mixed"}
        denom = counts(a, b, days, notices, at)
        if not denom:
            return {"status": "unknown_calendar"}
        u = [r.units for r in rs]
        periods.append(
            {
                "month": str(m)[:7],
                "start": str(a),
                "end": str(b),
                "low": min(u),
                "high": max(u),
                "days": denom,
                "by": str(max(r.public for r in rs)),
            }
        )
    return {
        "status": "ok",
        "mode": modes.pop(),
        "periods": periods,
        "steps": slopes(periods),
    }


def signals(current, prior, delta):
    def trend(data, key):
        x, y = data.get("steps", {}).get(key, (0, 0))
        return x if x == y else 0

    raw = {k: trend(current, k) for k in "WCB"}
    raw["H"] = trend(prior, "W")
    raw["A"] = raw["W"] if raw["W"] == raw["C"] else 0
    return {**{k: q if q * delta > 1 else 0 for k, q in raw.items()}, "V": raw["W"]}


def predict(l, views):
    return {a: -l / 2 if direction(l) * views.get(a, 0) < 0 else l for a in ARMS}


def replay(rows, refs, cal, lag, records, days, notices):
    tape = []
    for w, ref in zip(rows, refs, strict=True):
        at = date.fromisoformat(w["origin"])
        if at.day != 12 or any(w[k] != ref[k] for k in ("origin", "issued_on")):
            raise ValueError("different issue origins")
        keys = {k: ref[k] for k in ("origin", "issued_on", "reference_month")}
        left, _, right = history(cal, keys, lag)
        active = "2021-07" <= str(at)[:7] <= "2026-04"
        cells = {}
        for k, c in w["cities"].items():
            trace = {}
            views = {}
            if active and k in CITIES:
                cur, old = [window(records[k], at, i, days, notices) for i in (1, 2)]
                delta = cal[right][1][k] - cal[left][1][k]
                views = signals(cur, old, delta)
                trace = {"current": cur, "prior": old, "delta": delta, "views": views}
            f = {a: c["forecast_pct"][a] for a in "NL"}
            f.update(predict(f["L"], views))
            signs = {a: direction(x) for a, x in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
                **trace,
            }
        tape.append({**keys, "cities": cells})
    return tape


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "months": len(seq),
        "n": len(rows),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "pairs": {a: paired(rows, a, "L") for a in ARMS},
    }


def city_detail(seq, k):
    cs = [w["cities"][k] for w in seq if "current" in w["cities"].get(k, {})]

    def missed(c):
        return c["forecast_sign"]["L"] * c["observed_sign"] < 0

    ready = [c for c in cs if c["current"]["status"] == "ok"]
    return {
        "months": len(cs),
        "errors": sum(map(missed, cs)),
        "ready_errors": sum(map(missed, ready)),
        "availability": {
            v: dict(Counter(c[v]["status"] for c in cs)) for v in ("current", "prior")
        },
        "volume": {
            a: sum(x == y != 0 for x, y in (c["current"]["steps"][a] for c in ready))
            for a in "WCB"
        },
        "changes": {
            a: paired(
                [c for c in cs if c["forecast_sign"][a] != c["forecast_sign"]["L"]],
                a,
                "L",
            )
            for a in ARMS
        },
    }


def stress(seq):
    exposure: Counter[str] = Counter()
    changes = []
    for w in seq:
        for k, c in w["cities"].items():
            if c["forecast_sign"]["W"] == c["forecast_sign"]["L"]:
                continue
            changes.append(c)
            for p in c["current"]["periods"]:
                exposure[k + ":" + p["month"]] += int(hit(c, "W")) - int(hit(c, "L"))
    return {
        "spaced": separated(seq, "W"),
        "by_report": dict(exposure),
        "without_report": paired(changes, "W", "L")["net"]
        - max([0, *exposure.values()]),
        "without_last_five": summary(seq[:-5])["pairs"]["W"],
    }


def report(seq, members, baseline):
    tape = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    z = {"all": summary(tape), "recent": summary(tape[-70:]), "stress": stress(tape)}
    for tag in ("all", "recent"):
        for a in "NL":
            if z[tag]["scores"][a] != baseline[tag]["scores"][a]:
                raise ValueError("benchmark drift")
    return z


def passes(z, key):
    if key == "external":
        return z["all"]["pairs"]["W"]["net"] > 0
    for tag in ("all", "recent"):
        s = z[tag]["scores"]
        if any(
            s["W"]["hits"] <= s[a]["hits"]
            or s["W"]["mae_pp"] > s[a]["mae_pp"]
            or s["W"]["directional_n"] < s[a]["directional_n"]
            for a in "NL"
        ):
            return False
    h = z["stress"]
    f = z["all"]["scores"]
    return key == "primary" or (
        min(h["spaced"]["net"], h["without_report"], h["without_last_five"]["net"]) > 0
        and all(f["W"]["hits"] > f[a]["hits"] for a in ARMS[1:])
    )
