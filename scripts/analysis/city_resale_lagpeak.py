"""Early weakness in a rising market, with price-grid-safe comparisons."""

from .city_direction import direction
from .city_resale_flatfill import bounds, history

ARMS = "PABCDEW"


def evidence(prices, main, k):
    pool = [j for j in main if j != k]
    if not pool or len(prices) != 3:
        raise ValueError("need three months and other cities")
    breadth = []
    wins = []
    lag = []
    near = []
    for row in prices:
        moves = [row[j] - 1000 for j in pool]
        breadth.append(sum(direction(x) for x in moves))
        wins.append(sum(x > 0 for x in moves))
        gaps = [row[j] - row[k] for j in pool]
        lag.append(sum(x > 1 for x in gaps))
        near.append(sum(x > 0 for x in gaps))

    def band(city):
        return bounds([row[city] for row in prices])

    high = band(k)[2]
    return {
        "n": len(pool),
        "net": breadth,
        "up": wins,
        "strict": lag,
        "near": near,
        "quarter": sum(band(j)[0] > high for j in pool),
    }


def decisions(proof):
    if proof is None:
        return ""

    def majority(count):
        return 2 * count > proof["n"]

    a, b, c = proof["net"]
    rising = majority(proof["up"][-1])
    lag = majority(min(proof["strict"]))
    fade = a > b > c
    broad = rising and fade
    flags = (
        broad and lag,
        fade and lag,
        rising and b > c and lag,
        broad and majority(proof["strict"][-1]),
        broad,
        broad and majority(min(proof["near"])),
        broad and majority(proof["quarter"]),
    )
    return "".join(a for a, ok in zip(ARMS, flags, strict=True) if ok)


def replay(g, cal, lag):
    tape = []
    for i, w in enumerate(g["windows"]):
        months = history(cal, w, lag)
        prices = [cal[m][1] for m in months]
        cells = {}
        for k, r in w["cities"].items():
            f = {a: r["forecast_pct"][a] for a in "NLJ"}
            proof = None
            if r["support"] is not None:
                if i < 19 or f["N"] <= 0 or f["L"] <= 0 or f["J"] != f["L"]:
                    raise ValueError("invalid expansion pool")
                proof = evidence(prices, g["groups"]["joint"], k)
            flags = decisions(proof)
            f.update({a: -f["L"] / 2 if a in flags else f["J"] for a in ARMS})
            signs = {a: direction(x) for a, x in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("different coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "evidence": proof,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append({**w, "cities": cells})
    return tape
