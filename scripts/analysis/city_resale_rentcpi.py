"""Only rent information released before the decision can oppose a local reversal."""

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction

ARMS = "PMYSTH"


def known(calendar, m, issued, strict=False):
    row = calendar.get(m)
    if row is None or row["strict" if strict else "at"] >= issued:
        return None
    return row


def pressures(row):
    if row is None:
        return dict.fromkeys("PMYS", 0)
    rent, service = row["rent"], row["service"]

    def concordant(pair):
        x, y = pair
        return direction(x) if x * y > 0 else 0

    d = concordant(rent)
    strong = all(d * (a - b) > 1 for a, b in zip(rent, service, strict=True))
    return {
        "P": d if strong else 0,
        "M": d,
        "Y": direction(rent[1]),
        "S": concordant(service),
    }


def signal(w, lag, calendar):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    m = w["reference_month"]
    if str(add_months(t, -lag))[:7] != m:
        raise ValueError("unexpected reference month")
    prior = str(add_months(t, -1))[:7]
    at = w["issued_on"]
    latest = known(calendar, prior, at)
    aligned = known(calendar, m, at)
    strict = known(calendar, prior, at, True)
    flags = pressures(latest)
    flags.update(T=pressures(strict)["P"], H=pressures(aligned)["P"])
    if lag == 1 and flags["H"] != flags["P"]:
        raise ValueError("revision is already aligned")
    return {
        "cpi_month": prior,
        "visible": latest is not None,
        "aligned": aligned is not None,
        "strict": strict is not None,
        "flags": flags,
    }


def predict(l, year, flags):
    d = direction(l)
    return {
        a: -l / 2 if d and direction(year - 1000) == v == -d else l
        for a, v in flags.items()
    }


def replay(rows, lag, calendar, prices):
    tape = []
    for w in rows:
        meta = signal(w, lag, calendar)
        p = prices[w["reference_month"]]
        if p["public_by_day"] > w["issued_on"]:
            raise ValueError("late local prices")
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NL"}
            year = p["ticks"]["resale"][k][1]
            f.update(predict(f["L"], year, meta["flags"]))
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("changed coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "year": year,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                **meta,
                "cities": cells,
            }
        )
    return tape
