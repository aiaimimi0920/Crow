"""Compare the Beijing late/early flow ratio with strictly earlier intervals."""

from datetime import date
from fractions import Fraction
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_resale_bjhalf import counts
from .city_resale_origintrace import apply
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def ratios(t, v):
    m = add_months(date.fromisoformat(t).replace(day=1), -1)
    early = v["early"]
    lo, hi = v["full"]
    if not 0 < early <= lo <= hi:
        raise ValueError("invalid month interval")
    return [
        [Fraction((n - early) * a, early * b) for n in (lo, hi)]
        for a, b in zip(counts(m, 1, 15), counts(m, 16), strict=True)
    ]


def trend(now, base):
    return int(now[0] > base[1]) - int(now[1] < base[0])


def pack(values):
    return [[[v.numerator, v.denominator] for v in pair] for pair in values]


def baseline(snaps, original):
    previous = {}
    result = {}
    for t, v in sorted(snaps.items()):
        if not v["full"] or (original and v["added"][0]):
            continue
        r = ratios(t, v)
        if len(previous) >= 3:
            center = [
                [median(x[i][j] for x in previous.values()) for j in (0, 1)]
                for i in (0, 1)
            ]
            b, c = [trend(x, y) for x, y in zip(r, center, strict=True)]
            p = b if b == c else 0
            d = p if v["B"] == [p, p] else 0
            result[t] = {
                "current": pack(r),
                "center": pack(center),
                "earlier": list(previous),
                "explicit": v["explicit"],
                "signals": [p, b, c, d],
            }
        previous[t] = r
    return result


def replay(g, views):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        rows = {}
        if t in views:
            h = w["cities"]["北京"]["forecast_sign"]["A"]
            r = views[t]
            actions = "".join(
                a for a, s in zip("PBCD", r["signals"], strict=True) if h * s < 0
            )
            rows["北京"] = dict(r, actions=actions)
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def pressure(rows, known):
    parts = {}
    for k, fn in (
        ("early", lambda r: r["origin"] < "2015"),
        ("late", lambda r: r["origin"] >= "2015"),
        ("dated", lambda r: r["explicit"]),
        ("both_wrong", lambda r: r["origin"] in known),
    ):
        selected = [r for r in rows if fn(r)]
        parts[k] = {"support": len(selected), "action": summarize(selected, "P")}
    return parts
