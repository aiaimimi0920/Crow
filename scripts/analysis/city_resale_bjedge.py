"""Check both calendar edges and restrict old evidence without resolving conflicts."""

import re
from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import scores
from .city_paired_study import summarize
from .city_resale_bjflash import CITY, changes, replay, signals
from .city_reversal_metrics import paired

EXCLUDE = {"4-8-5806401", "4-8-7821205", "4-8-7822521"}
LEVELS = ("original", "clean", "same_article", "numeric")
PAIRS = ("F-N", "P-N", "M-N", "F-M", "V-N")


def registered(data, day):
    bands = []
    for lag in (-2, -1):
        m = add_months(day.replace(day=1), lag)
        units = []
        for r in data.get(m, ()):
            if r.public >= day or r.indexed:
                continue
            if r.start != m or r.end != add_months(m, 1) - timedelta(days=1):
                raise ValueError("not a calendar month")
            units.append(r.units)
        bands.append([min(units), max(units)] if units else None)
    a, b = bands
    return bands, int(b[0] > a[1]) - int(b[1] < a[0]) if a and b else 0


def restrict(rows, ev, level):
    if level not in LEVELS:
        raise ValueError("unknown source filter")
    if level == "original":
        return ev
    selected = [
        r
        for r in rows
        if r["cache_id"] in ev["sources"] and r["cache_id"] not in EXCLUDE
    ]
    p, v = ev["P"], ev["V"]
    if level == "clean":
        if not any(r["price"] for r in selected):
            p = 0
        if not any(r["volume"] for r in selected):
            v = 0
    elif not any(
        r["price"]
        and r["volume"]
        and (level == "same_article" or re.search(r"[0-9][%％]", r["price_anchor"]))
        for r in selected
    ):
        p = v = 0
    return {**ev, "P": p, "V": v, "F": p if p == v else 0, "D": p if p * v < 0 else 0}


def freeze(days, rows, data):
    panel = {}
    for t in days:
        ev = signals(rows, t)
        if t >= "2020-11":
            if ev["votes"]["V"]:
                raise ValueError("news must not override registrations")
            bands, v = registered(data, date.fromisoformat(t))
            p = ev["P"]
            ev.update(bands=bands, V=v, F=p if p == v else 0, D=p if p * v < 0 else 0)
        panel[t] = ev
    return panel


def score(windows, frozen, *, local=True):
    # M is the price-only action on exactly the dates with BOTH directions.
    rows = replay(windows, frozen)
    for w in rows:
        ev = frozen[w["origin"]]
        if local:
            w["cities"] = {CITY: w["cities"][CITY]}
        for k, c in w["cities"].items():
            key = "P" if k == CITY and ev["P"] * ev["V"] else "N"
            for field in ("forecast_sign", "forecast_pct"):
                c[field]["M"] = c[field][key]
    if local:
        # The 18-month segment cannot support a 24-month block. Use the
        # full four-city calendar for both predeclared interval checks.
        cells = [w["cities"][CITY] for w in rows]
        summary = {
            "n": len(cells),
            "scores": {k: scores(cells, k) for k in "NFPMV"},
            "pairs": {p: paired(cells, *p.split("-")) for p in PAIRS},
        }
    else:
        summary = summarize(rows, PAIRS)
    summary["changes"] = {k: changes(rows, k) for k in "FPMV"}
    summary["available"] = {
        k: sum(bool(ev[k]) for ev in frozen.values()) for k in "PVFD"
    }
    return summary


def evaluate(windows, panel, articles, old):
    before = {t: v for t, v in panel.items() if t < "2013-04"}
    after = {t: v for t, v in panel.items() if t >= "2020-11"}
    middle = {t: v for t, v in panel.items() if t not in before and t not in after}
    if (len(before), len(middle), len(after)) != (18, 91, 66):
        raise ValueError("wrong calendar span")

    def subset(frozen):
        return score([w for w in windows if w["origin"] in frozen], frozen)

    result = {
        "before": subset(before),
        "after": subset(after),
        "all": score(windows, panel, local=False),
        "sensitivity": {
            level: subset(
                {t: restrict(articles, ev, level) for t, ev in middle.items()}
            )
            for level in LEVELS
        },
    }
    original = result["sensitivity"]["original"]
    if any(original["scores"][k] != old["study"]["scores"][k] for k in "NFPV"):
        raise ValueError("historical comparison changed")
    result["checks"] = {}
    for key in ("before", "after"):
        s = result[key]
        diff = s["pairs"]["F-N"]
        result["checks"][key] = {
            "net_gain": diff["net"] > 0,
            "mae": diff["mae_delta_pp"] <= 0,
            "matched_price": s["pairs"]["F-M"]["net"] > 0,
            "coverage": s["scores"]["N"]["coverage"] == s["scores"]["F"]["coverage"],
        }
    result["checks"]["intervals"] = {
        k: v["F-N"]["hit_delta_pp"][0] > 0
        for k, v in result["all"]["intervals"].items()
    }
    return result
