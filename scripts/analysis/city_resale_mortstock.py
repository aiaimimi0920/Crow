"""Detect bullish calls against both a weak mortgage stock and falling local prices."""

from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history

ARMS = "PWAZH"


def half(value):
    return Fraction(1, 2 * 10 ** len(value.partition(".")[2]))


def select(series, origin, issued, clock):
    t = date.fromisoformat(origin).replace(day=1)
    first = add_months(t, -4)
    latest = max(
        (m for m, r in series.items() if first <= m < t and r[clock] < issued),
        default=None,
    )
    if latest is None:
        return None
    r = series[latest]
    upper = Fraction(r["pct"]) + half(r["pct"])
    return {
        "quarter": r["quarter"],
        "by": r[clock],
        "weak": upper < Fraction(r["income"]) - half(r["income"]),
        "negative": upper < 0,
    }


def predict(l, ticks, report, relaxed):
    if ticks is not None and len(ticks) != 12:
        raise ValueError("unpaired price history")
    down = ticks is not None and prod(2 * v + 1 for v in ticks) < 2000**12
    eligible = direction(l) > 0 and ticks is not None and bool(report)
    weak = eligible and report["weak"]
    flags = {
        "P": weak and down,
        "W": weak,
        "A": eligible and down,
        "Z": eligible and down and report["negative"],
        "H": direction(l) > 0 and down and bool(relaxed) and relaxed["weak"],
    }
    return {k: -l / 2 if ok else l for k, ok in flags.items()}, eligible, down


def replay(seq, cal, lag, series):
    out = []
    for w in seq:
        keys = {k: w[k] for k in ("origin", "issued_on", "reference_month")}
        end = history(cal, keys, lag)[-1]
        dates = [add_months(end, j) for j in range(-11, 1)]
        if any(str(cal[d][0]) > w["issued_on"] for d in dates if d >= min(cal)):
            raise ValueError("unpublished price")
        strict, relaxed, actual = [
            select(series, w["origin"], w["issued_on"], clock)
            for clock in ("strict", "relaxed", "actual")
        ]
        if actual:
            raise ValueError("review actual retrieval overlap")
        cells = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            ticks = None
            if all(d in cal and k in cal[d][1] for d in dates):
                ticks = [cal[d][1][k] for d in dates]
            elif dates[0] >= date(2013, 1, 1):
                raise ValueError("incomplete annual history")
            update, eligible, down = predict(f["L"], ticks, strict, relaxed)
            f.update(update)
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "eligible": eligible,
                "annual_down": down,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        out.append({**keys, "report": strict, "relaxed": relaxed, "cities": cells})
    return out
