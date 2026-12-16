"""Compare price-only and teacher-dependent predictions on identical rows."""

from datetime import date
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_decay_stability import blocks
from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_resale_distill import (
    Month,
    admitted,
    fit,
    forecast,
    inputs,
    overlay,
    training_month,
)
from .city_reversal_metrics import paired

ARMS = "NLCTDHP"


def replay(rows, cal, lag, pool):
    past: list[Month] = []
    tape = []
    for w in rows:
        cities = sorted(w["cities"])
        local, x = inputs(cal, w, lag, cities, pool)
        ready = admitted(past, w["reference_month"], w["issued_on"])
        models, trace = fit(ready, x, cities)
        calls = {k: forecast(local[k], models.get(k)) for k in cities}
        result = {}
        for k in cities:
            cell = w["cities"][k]
            n, l = [cell["forecast_pct"][a] for a in "NL"]
            f = {**calls[k], "N": n, "L": l, "P": overlay(l, models.get(k))}
            signs = {a: direction(v) for a, v in f.items()}
            if len({bool(s) for s in signs.values()}) != 1:
                raise ValueError("changed coverage")
            result[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "raw": models.get(k),
                "observed_pct": cell["observed_pct"],
                "observed_sign": cell["observed_sign"],
            }
        tape.append(
            {
                **{k: w[k] for k in ("origin", "issued_on", "reference_month")},
                "fit": trace,
                "cities": result,
            }
        )
        if x is not None:
            past.append(training_month(w, x, pool, cal))
    return tape


def separated(seq, arm):
    next_date: dict[str, date] = {}
    batch = []
    for w in seq:
        t = date.fromisoformat(w["origin"])
        for k, c in w["cities"].items():
            if c["forecast_sign"][arm] == c["forecast_sign"]["L"]:
                continue
            if k not in next_date or t >= next_date[k]:
                batch.append(c)
                next_date[k] = add_months(t, 6)
    return paired(batch, arm, "L")


def summary(seq):
    cells = [c for w in seq for c in w["cities"].values()]
    pairs = {a + "-" + b: paired(cells, a, b) for a in "CTDHP" for b in "NL"}
    stats = {k: scores(cells, k) for k in ARMS}
    return {
        "n": len(cells),
        "months": len(seq),
        "start": seq[0]["origin"],
        "scores": stats,
        "pairs": pairs,
        "agreement_L": {
            a: sum(c["forecast_sign"][a] == c["forecast_sign"]["L"] for c in cells)
            for a in "CTDH"
        },
        "spaced": {a: separated(seq, a) for a in "HP"},
    }


def instability(seq):
    diff = {
        a: [
            100 * mean(int(hit(c, a)) - int(hit(c, "L")) for c in w["cities"].values())
            for w in seq
        ]
        for a in "HP"
    }
    return {str(n): blocks(diff, n) for n in (12, 24)}


def report(rows, keys, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in keys}} for w in rows]
    fitted = [w for w in seq if w["fit"]["months"] >= 36]
    if not fitted or fitted != seq[-len(fitted) :]:
        raise ValueError("non-contiguous fitted evaluation")
    out = {"all": summary(seq), "fit": summary(fitted), "recent": summary(seq[-70:])}
    if prior:
        for tag in ("all", "recent"):
            for a in "NL":
                if out[tag]["scores"][a] != prior[tag]["scores"][a]:
                    raise ValueError("teacher benchmark drift")
    if "北京" in keys and len(keys) == 4:
        out["without_bj"] = summary(
            [
                {**w, "cities": {k: c for k, c in w["cities"].items() if k != "北京"}}
                for w in fitted
            ]
        )
        out["blocks"] = instability(fitted)
    return out


def passes(z, arm, core):
    if core:
        for tag in ("all", "fit", "recent"):
            for key in "NL":
                p = z[tag]["pairs"][arm + "-" + key]
                if p["net"] <= 0 or p["mae_delta_pp"] > 0:
                    return False
        if z["fit"]["spaced"][arm]["net"] <= 0:
            return False
        return "without_bj" not in z or z["without_bj"]["pairs"][arm + "-L"]["net"] > 0
    return z["fit"]["pairs"][arm + "-L"]["net"] > 0
