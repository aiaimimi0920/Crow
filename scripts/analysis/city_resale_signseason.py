"""Same-city year-on-year controls for volume-induced reversals."""

from datetime import date, timedelta
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_askpress import LOCAL
from .city_reversal_metrics import paired

PAIRS = tuple(a + "-F" for a in "SYDAXL") + ("T-B", "S-B", "S-J", "S-K", "S-N")


def last_year(data, t, period):
    at = date.fromisoformat(t)
    bands, days = [], []
    for offset in range(-18, -12):
        m = add_months(at.replace(day=1), offset)
        rows = [r for r in data.get(m, ()) if not r.indexed and r.public < at]
        if not rows:
            return {"status": "gap"}
        if period == "calendar":
            start, end = m, add_months(m, 1) - timedelta(days=1)
        elif period == "cut25":
            start, end = add_months(m, -1).replace(day=26), m.replace(day=25)
        else:
            raise ValueError("unknown reporting period")
        if any((r.start, r.end) != (start, end) for r in rows):
            return {"status": "different_period"}
        units = [r.units for r in rows]
        bands.append((min(units), max(units), (end - start).days + 1))
        days.extend(r.public for r in rows)
    return {"status": "ok", "bounds": bands, "published": str(max(days))}


def ratios(current, previous):
    def daily(q):
        lo, hi, days = map(sum, zip(*q, strict=True))
        return Fraction(lo, days), Fraction(hi, days)

    def divide(x, y):
        return x[0] / y[1], x[1] / y[0]

    def quarters(seq):
        if len(seq) != 6:
            raise ValueError("expected two complete quarters")
        first, second = daily(seq[:3]), daily(seq[3:])
        return divide(second, first), second

    now, end = quarters(current)
    old, base = quarters(previous)
    low, high = divide(now, old)
    return {
        "lo": str(low),
        "hi": str(high),
        "weak": high < 1,
        "strong": low > 1,
        "below": end[1] < base[0],
    }


def filter_calls(j, f, b, signal):
    p = dict.fromkeys("SYDAXL", f)
    p["T"] = b
    if signal["status"] == "ok":
        weak, below = signal["weak"], signal["below"]
        if weak:
            p.update(S=j, T=j, L=j / 2)
        if below:
            p["Y"] = j
        if weak and below:
            p["D"] = j
        if weak or below:
            p["A"] = j
        if signal["strong"]:
            p["X"] = j
    return p


def replay(rows, ledger, data):
    events = {(e["origin"], e["city"]): e for e in ledger}
    seq, tape, gz = [], [], []
    for w in rows:
        cells = {}
        t = w["origin"]
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            j = f["J"]
            e = events.pop((t, k), None)
            if e and (e["j"] != j or w["issued_on"] != e["issued"]):
                raise ValueError("unmatched origin")
            base, b = (e["forecast"][a] for a in "FB") if e else (j, j)
            p = filter_calls(j, base, b, {"status": "unchanged"})
            trial = k == "广州" and e is not None and e["trial"].get("O", j) > 0
            if e and (trial or (base != j and not e["credit"])):
                v = e["volume"]
                if not v["rise"] or v["published"] >= t:
                    raise ValueError("not a timely rise")
                info = last_year(data[k], t, v["period"])
                if info["status"] == "ok":
                    info.update(ratios(v["bounds"], info["bounds"]))
                if trial:
                    o = e["trial"]["O"]
                    calls = filter_calls(j, o, o, info)
                    gz.append(project(c, {**calls, "O": o}))
                else:
                    calls = filter_calls(j, base, b, info)
                    p = calls
                tape.append(
                    {
                        "origin": t,
                        "city": k,
                        "previous": info,
                        "truth": c["observed_sign"],
                        "calls": calls,
                    }
                )
            cells[k] = project(c, {**p, "F": base, "B": b, **{a: f[a] for a in "JKN"}})
        seq.append({**w, "cities": cells})
    if events or len({(e["origin"], e["city"]) for e in ledger}) != len(ledger):
        raise ValueError("unmatched ledger")
    return seq, tape, {a: paired(gz, a, "O") for a in "SY"}


def ceiling(tape):
    # Audit only. Equal upper bounds must enter a cut together.
    events = [e for e in tape if e["city"] in LOCAL and e["previous"]["status"] == "ok"]
    gains = dict.fromkeys(LOCAL, 0)
    path = [dict(gains)]
    for x in sorted({Fraction(e["previous"]["hi"]) for e in events}):
        for e in events:
            if Fraction(e["previous"]["hi"]) == x:
                gains[e["city"]] -= e["truth"]
        path.append(dict(gains))
    return {
        "eligible": len(events),
        "cuts": len(path),
        "best_min": max(min(g.values()) for g in path),
        "best_joint": max(sum(g.values()) for g in path),
    }
