"""Regional credit from the last available PBC vintage; no target data in decisions."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .run_city_resale_ridership_source import REGIONS

ARMS = "PWFABCDEHU"
REGION = {k: p for p, keys in REGIONS.items() for k in keys}


def latest(series, w):
    visible = {m: r for m, r in series.items() if r["available"] < w["issued_on"]}
    if not visible:
        return {"state": "unavailable"}
    m = max(visible)
    end = date.fromisoformat(m + "-01")
    prev = str(add_months(end, -12))[:7]
    data = {"month": m, "prior": prev, "available": visible[m]["available"]}
    t = date.fromisoformat(w["origin"]).replace(day=1)
    if end < add_months(t, -5):
        return {**data, "state": "stale"}
    if prev not in visible:
        return {**data, "state": "missing_pair"}
    if prev < "2023-01" <= m:
        return {**data, "state": "scope"}
    return {**data, "state": "ok", "prior_available": visible[prev]["available"]}


def contrast(new, old):
    r, e, t, b = [x - y for x, y in zip(new, old, strict=True)]
    return {"rmb": r, "indirect": e + t, "with_bills": e + t + b, "combined": r + e + t}


def select(f, tick, delta, used):
    s = direction(f["J"])
    if not s or s != direction(f["N"]) or s != direction(f["L"]) or delta is None:
        return ""
    bank = delta["rmb"] * s < -1
    indirect = delta["indirect"] * s < -2
    broad = delta["with_bills"] * s < -3
    combined = delta["combined"] * s < -3
    slow = s * (tick - 1000) < 0
    p = bank and indirect and slow
    flags = (
        p,
        bank and broad and slow,
        p and not used,
        bank and slow,
        indirect and slow,
        combined and slow,
        bank and indirect,
        slow,
        p and s > 0,
        p and s < 0,
    )
    return "".join(a for a, ok in zip(ARMS, flags, strict=True) if ok)


def replay(g, cal, lag, series):
    tape = []
    seen = set()
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        evidence = latest(series, w)
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            p = REGION[k]
            key = (evidence.get("month"), k)
            delta = None
            if evidence["state"] == "ok":
                delta = contrast(
                    *(series[evidence[x]]["values"][p] for x in ("month", "prior"))
                )
            flags = select(f, cal[m][1][k], delta, key in seen)
            if "P" in flags:
                seen.add(key)
            f.update({a: -f["L"] / 2 if a in flags else f["J"] for a in ARMS})
            signs = {a: direction(x) for a, x in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage changed")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "delta": delta,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append({**w, "cities": cells, "credit": evidence})
    return tape


def attribution(seq, a):
    table: Counter[str] = Counter()
    province: Counter[str] = Counter()
    release: Counter[str] = Counter()
    expected = 0.0
    for w in seq:
        for sign in (-1, 1):
            flags = []
            pool = []
            for k, c in w["cities"].items():
                s = c["forecast_sign"]
                if s["J"] != sign:
                    continue
                gain = -sign * c["observed_sign"]
                if s["E"] != sign:
                    pool.append(gain)
                if s[a] != sign:
                    if s["E"] == sign:
                        raise ValueError("outside candidate set")
                    flags.append(gain)
                    stamp = w["credit"]
                    province[REGION[k]] += gain
                    release[stamp["month"]] += gain
                    for name in ("month", "prior"):
                        table[stamp[name]] += gain
            if flags:
                expected += len(flags) * sum(pool) / len(pool)
    net = sum(release.values())
    return {
        "by_region": dict(province),
        "by_release": dict(release),
        "source_table": dict(table),
        "drop_one_table": net - max([0, *table.values()]),
        "expected": expected,
        "net": net,
    }
