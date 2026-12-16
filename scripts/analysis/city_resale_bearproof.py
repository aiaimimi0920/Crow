"""One-way use of a nine-month path certificate and a leave-city-out vote."""

from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit
from .city_resale_flatfill import history
from .city_resale_pathcert import ARMS
from .city_reversal_metrics import paired


def bear(proof):
    return proof["state"] == "ok" and proof["joint"][2] < 0


def choice(proof, j, votes, n, nominal):
    if (
        j <= 0
        or proof["state"] != "ok"
        or proof["monthly"][3]
        or proof["joint"][1] != 1
    ):
        return ""
    negative = proof["joint"][3] < 0
    broad = 2 * votes > n
    active = (
        negative and broad,
        negative,
        broad and nominal < 0,
        broad,
        negative and not broad,
    )
    return "".join(a for a, ok in zip(ARMS, active, strict=True) if ok)


def ballot(cities, groups):
    records = {}
    for group in ("joint", "market16"):
        members = groups[group]
        down = {k: bear(cities[k]["evidence"]) for k in members}
        count = sum(down.values())
        for k in members:
            records[k] = (count - down[k], len(members) - 1)
    if set(cities) != records.keys():
        raise ValueError("unmatched electorate")
    return records


def replay(g, cal, lag):
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        rows = w["cities"]
        votes = ballot(rows, g["groups"]) if i >= 19 else {}
        cells = {}
        for k, c in rows.items():
            f = {a: c["forecast_pct"][a] for a in "NLJ"}
            evidence = c["evidence"]
            flags = ""
            note = None
            if evidence["state"] == "ok":
                v, n = votes[k]
                nominal = prod(cal[add_months(m, -j)][1][k] for j in range(9)) - 1000**9
                note = {
                    "bears": v,
                    "others": n,
                    "nominal": (nominal > 0) - (nominal < 0),
                }
                flags = choice(evidence, direction(f["J"]), v, n, nominal)
            if ("A" in flags) != (
                c["forecast_sign"]["P"] == -1 and c["forecast_sign"]["J"] == 1
            ):
                raise ValueError("different one-sided trigger")
            f.update({a: -f["J"] / 2 if a in flags else f["J"] for a in ARMS})
            signs = {a: direction(x) for a, x in f.items()}
            if any(bool(signs[a]) != bool(signs["J"]) for a in ARMS):
                raise ValueError("changed coverage")
            cells[k] = {**c, "forecast_pct": f, "forecast_sign": signs, "ballot": note}
        tape.append({**w, "cities": cells})
    return tape


def moved(c, a):
    return c["forecast_sign"][a] != c["forecast_sign"]["J"]


def split(seq, members):
    subsets: dict[str, list] = {"P": [], "B": [], "PB": []}
    events = []
    for w in seq:
        for k in members:
            c = w["cities"][k]
            tag = "".join(a for a in "PB" if moved(c, a))
            if tag:
                subsets[tag].append(c)
            if moved(c, "A"):
                events.append(
                    {
                        "origin": w["origin"],
                        "city": k,
                        "reference_month": w["reference_month"],
                        **c["ballot"],
                        "correct": hit(c, "A"),
                    }
                )
    return {
        "events": events,
        "subsets": {k: paired(v, k[0], "J") for k, v in subsets.items()},
    }


def thresholds(seq, members):
    rows = [
        (i, c)
        for i, w in enumerate(seq)
        for k in members
        if moved((c := w["cities"][k]), "A")
    ]

    def one(j):
        selected = [(i, c) for i, c in rows if c["ballot"]["bears"] >= j]

        def result(start):
            res = paired([c for i, c in selected if i >= start], "A", "J")
            return res["net"], res["mae_delta_pp"]

        return {"all": result(0), "recent": result(len(seq) - 70)}

    return [one(j) for j in range(53)]


def eligible(row):
    return all(
        net >= int(tag == "all") and (mae is None or mae <= 0)
        for tag, (net, mae) in row.items()
    )
