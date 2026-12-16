"""Real-time consecutive alerts; retrospective run lengths are never inputs."""

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .run_city_resale_giveback import changed

ARMS = "POIDSTF"


def predict(l, previous, signal, complete, fresh):
    if signal and (not complete or direction(l) != 1):
        raise ValueError("unexpected bullish warning")
    count = previous + 1 if signal else 0
    flags = {
        "P": count >= 2,
        "O": count == 1,
        "I": signal,
        "D": previous > 0 and complete and direction(l) > 0,
        "S": count == 2,
        "T": count >= 3,
        "F": count >= 2 and fresh,
    }
    return {k: -l / 2 if ok else l for k, ok in flags.items()}, count


def fresh_month(table, k, issued):
    if table["public_by_day"] > issued:
        raise ValueError("unpublished fresh month")
    t = table["ticks"]
    return all(
        r[0] + 1 < n[0] for r, n in zip(t["resale"][k], t["new"][k], strict=True)
    )


def adjacent(past, current):
    if past is None:
        return False
    return (
        past["issued_on"] < current["issued_on"]
        and str(add_months(date.fromisoformat(past["origin"]), 1)) == current["origin"]
        and str(add_months(date.fromisoformat(past["reference_month"] + "-01"), 1))[:7]
        == current["reference_month"]
    )


def replay(seq, source):
    out = []
    past = None
    for w in seq:
        if not adjacent(past, w):
            past = None
        cells = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            prior = past["cities"].get(k) if past is not None else None
            previous = prior["streak"] if prior else 0
            signal = changed(c, "P")
            fresh = signal and fresh_month(
                source[w["reference_month"]], k, w["issued_on"]
            )
            update, count = predict(f["L"], previous, signal, c["complete"], fresh)
            if update["I"] != c["forecast_pct"]["P"]:
                raise ValueError("instant alert drift")
            f.update(update)
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage drift")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "eligible": signal,
                "streak": count,
                "fresh": fresh,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        reports = w["reports"]
        if past is not None:
            if past["reports"][-3:] != reports[:3]:
                raise ValueError("nonconsecutive source windows")
            reports = past["reports"][-4:-3] + reports
        past = {**w, "reports": reports, "cities": cells}
        out.append(past)
    return out
