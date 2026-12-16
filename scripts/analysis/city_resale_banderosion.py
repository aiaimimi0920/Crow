"""Erosion of the existing-home premium, separating annual and fresh price changes."""

from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bandyear import annual
from .city_resale_flatfill import history

ARMS = "PYQMDVFT"


def state(pair, guard=1):
    r, n = pair
    if len(r) != 4 or len(n) != 4:
        raise ValueError("need four consecutive releases")
    r0, n0 = r[0][1], n[0][1]
    lead = r0 > 1000 and r0 > n0 + guard
    annual_drop = (2 * r[-1][1] + guard) * (2 * n0 + guard) < (2 * r0 - guard) * (
        2 * n[-1][1] - guard
    )
    high = prod(2 * x + guard for x, _ in r[1:])
    low = prod(2 * x - guard for x, _ in n[1:])
    return lead, annual_drop, high < low, high < 2000**3


def predict(l, bands, totals):
    if direction(l) <= 0 or bands is None:
        return dict.fromkeys(ARMS, l), False
    if len(bands) != 3:
        raise ValueError("need three matched areas")
    tests = [state(p) for p in bands]
    lead, year, quarter, fall = map(all, zip(*tests, strict=True))
    flags = {
        "P": lead and year and quarter,
        "Y": lead and year,
        "Q": lead and quarter,
        "M": sum(all(s[:3]) for s in tests) >= 2,
        "D": year and quarter,
        "V": all(all(state(p, 0)[:3]) for p in bands),
        "F": lead and year and quarter and fall,
        "T": all(state(totals)[:3]),
    }
    return {a: -l / 2 if ok else l for a, ok in flags.items()}, lead


def observations(months, source, pair, k):
    tables = [source.get(str(d)[:7]) for d in months]
    if not all(annual(t, k) is not None for t in tables):
        return None, None
    bands = [
        [[t["ticks"][tag][k][i] for t in tables] for tag in ("resale", "new")]
        for i in range(3)
    ]
    # The 52-city resale panel also stores an optional fixed-base column.
    totals = [[book[d]["ticks"][k][:2] for d in months] for book in pair]
    return bands, totals


def replay(seq, cal, lag, source, pairs):
    out = []
    market = {k: pair for pair in pairs for k in pair[0][min(pair[0])]["ticks"]}
    for w in seq:
        keys = {k: w[k] for k in ("origin", "issued_on", "reference_month")}
        end = history(cal, keys, lag)[-1]
        dates = [add_months(end, i) for i in range(-3, 1)]
        for d in dates:
            r = source.get(str(d)[:7])
            if r and (
                r["public_by_day"] != str(cal[d][0])
                or r["public_by_day"] > w["issued_on"]
            ):
                raise ValueError("mismatched or unavailable release")
        cells = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            bands, totals = observations(dates, source, market[k], k)
            update, eligible = predict(f["L"], bands, totals)
            f.update(update)
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "complete": bands is not None,
                "eligible": eligible,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        out.append({**keys, "reports": [str(d)[:7] for d in dates], "cities": cells})
    return out
