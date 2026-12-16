"""Filter broad false recoveries by the city's annual resale lead over new homes."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_pmi_once import prices
from .city_resale_dualleader import compare
from .city_resale_leaderbase import bounds

ARMS = "PDCYRKTUWMJ"


def strength(pair, m, k, at, points):
    y, g = points[k]
    local, rank = compare(k, points)[:2]
    if add_months(m, -11) < min(pair[0]):
        return {
            "ready": False,
            "up": False,
            "down": False,
            "positive": y > 1000,
            "local": local,
            "leader": rank,
        }
    (low, high), (new_low, new_high) = [
        bounds(cal[m]["ticks"][k][1], prices(cal, m, k, 12, at), 1, False)
        for cal in pair
    ]
    return {
        "ready": True,
        "positive": y > 1000,
        "local": local,
        "leader": rank,
        "up": local and low > 1 and low > new_high,
        "down": y < 1000 and g < -1 and high < 1 and high < new_low,
    }


def decide(n, l, f, s, down, up, total, proof):
    falling = l > 0 and f < 0
    d = falling and s > 0
    p = d and proof["ready"] and not proof["up"]
    reverse = l < 0 and f > 0 and s < 0
    flags = {
        "P": p,
        "D": d,
        "C": d and not proof["local"],
        "Y": d and not proof["positive"],
        "R": d and proof["ready"] and not (proof["up"] and proof["leader"]),
        "K": d and n > 0,
        "T": p and 3 * down >= 2 * total,
        "U": p and 3 * up >= 2 * total,
        "W": falling and proof["ready"] and not proof["up"],
        "M": p or (reverse and proof["ready"] and not proof["down"]),
        "J": d or reverse,
    }
    return {a: -l / 2 if ok else l for a, ok in flags.items()}


def replay(g, pairs):
    tape = []
    for i, w in enumerate(g["windows"]):
        home = w["cities"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        leaders = g["groups"]["joint"] if i >= 19 else []
        negatives = {k for k in leaders if home[k]["forecast_sign"]["L"] < 0}
        positives = {k for k in leaders if home[k]["forecast_sign"]["T"] > 0}
        table = {}
        if leaders:
            for pair in pairs:
                a, b = (cal[m] for cal in pair)
                if max(a["public_by_day"], b["public_by_day"]) > w["issued_on"]:
                    raise ValueError("unpublished annual prices")
                pts = {
                    k: (x[1], x[1] - b["ticks"][k][1]) for k, x in a["ticks"].items()
                }
                for k in pts:
                    if home[k]["forecast_sign"]["L"] * home[k]["full_vote"] < 0:
                        table[k] = strength(pair, m, k, w["issued_on"], pts)
        cells = {}
        for k, r in home.items():
            n, l = (r["forecast_pct"][a] for a in "NL")
            proof = table.get(k)
            actions = dict.fromkeys(ARMS, l)
            if proof:
                size = len(leaders) - int(k in leaders)
                actions = decide(
                    n,
                    l,
                    r["full_vote"],
                    r["simple_vote"],
                    len(negatives - {k}),
                    len(positives - {k}),
                    size,
                    proof,
                )
            if actions["J"] != r["forecast_pct"]["P"]:
                raise ValueError("different twin vote")
            f = {"N": n, "L": l, **actions}
            signs = {a: direction(x) for a, x in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("coverage changed")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "evidence": proof,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "cities": cells,
            }
        )
    return tape


def contrast(seq):
    expected = 0.0
    saved = lost = 0
    years: Counter[str] = Counter()
    spring = 0
    for w in seq:
        pool = [
            c
            for c in w["cities"].values()
            if c["forecast_sign"]["L"] != c["forecast_sign"]["D"]
        ]
        acted = [c for c in pool if c["forecast_sign"]["P"] < 0]
        if pool:
            expected -= len(acted) * sum(c["observed_sign"] for c in pool) / len(pool)
        for c in pool:
            y = c["observed_sign"]
            if c["forecast_sign"]["P"] > 0:
                saved += y > 0
                lost += y < 0
            else:
                years[w["origin"][:4]] -= y
                if "2023-04" <= w["origin"] < "2023-07":
                    spring -= y
    return {
        "uniform_net": expected,
        "protected_right": saved,
        "protected_wrong": lost,
        "excluding_2023": sum(years.values()) - years["2023"],
        "excluding_spring": sum(years.values()) - spring,
    }


def earliest(tapes, members):
    log: dict[tuple[str, str], tuple[str, int]] = {}
    for tape in tapes.values():
        for w in tape:
            for k in set(members) & w["cities"].keys():
                c = w["cities"][k]
                if c["forecast_sign"]["P"] == c["forecast_sign"]["L"]:
                    continue
                key = k, w["reference_month"]
                if key not in log or w["issued_on"] < log[key][0]:
                    log[key] = (w["issued_on"], -c["observed_sign"])
    return {"n": len(log), "net": sum(x for _, x in log.values())}
