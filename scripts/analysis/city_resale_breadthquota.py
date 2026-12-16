"""One-sided changes in the number of bullish cities. Outcomes only enter audit."""

from fractions import Fraction
from itertools import groupby

from .city_direction import direction
from .city_resale_flatfill import history

POOLS = ("joint", "market16")
ARMS = "PABCD"


def flows(cells, previous, ticks, old, members):
    n = len(members)
    breadth = sum(
        (int(ticks[k] > 1000) - int(ticks[k] < 1000))
        - (int(old[k] > 1000) - int(old[k] < 1000))
        for k in members
    )
    votes = sum(
        cells[k]["forecast_sign"]["J"] - previous[k]["forecast_sign"]["J"]
        for k in members
    )
    return Fraction(breadth, 2 * n), Fraction(votes, 2 * n)


def quota(n, *rates):
    if all(r > 0 for r in rates) or all(r < 0 for r in rates):
        return int(n * min(rates, key=abs))
    return 0


def blocks(cells, members, side, rank):
    eligible = [k for k in members if cells[k]["forecast_sign"]["J"] == -side]

    def order(k):
        x = cells[k]["rank"]
        return -side * x["P"] if rank else abs(x["J"])

    return [
        sorted(block) for _, block in groupby(sorted(eligible, key=order), key=order)
    ]


def take(order, n):
    out: list[str] = []
    for group in order:
        if len(out) + len(group) > n:
            break
        out.extend(group)
    return out


def plan(cells, members, x, y, z):
    n = len(members)
    rates = ((x, y, z), (x,), (z,), (x, y), (x, y, z))
    requests = {a: quota(n, *r) for a, r in zip(ARMS, rates, strict=True)}
    chosen = {}
    for a, q in requests.items():
        order = blocks(cells, members, 1 if q > 0 else -1, a == "D") if q else []
        chosen[a] = take(order, abs(q))
    return {"rates": list(map(str, (x, y, z))), "requests": requests, "chosen": chosen}


def convert(c, k, p):
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    f.update({a: -f["J"] / 2 if p and k in p["chosen"][a] else f["J"] for a in ARMS})
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("coverage changed")
    return {
        **{a: c[a] for a in ("observed_pct", "observed_sign", "rank")},
        "forecast_pct": f,
        "forecast_sign": signs,
    }


def replay(g, cal, lag):
    tape = []
    for i, w in enumerate(g["windows"]):
        old, m = history(cal, w, lag)[-2:]
        active = i >= 20 and all(c["rank"] for c in w["cities"].values())
        plans = {}
        groups = g["groups"]
        if active:
            prev = g["windows"][i - 1]
            if (
                str(old)[:7] != prev["reference_month"]
                or prev["issued_on"] >= w["issued_on"]
            ):
                raise ValueError("misaligned previous vote")
            rates = {
                tag: flows(
                    w["cities"], prev["cities"], cal[m][1], cal[old][1], groups[tag]
                )
                for tag in POOLS
            }
            for tag, other in (POOLS, POOLS[::-1]):
                x, z = rates[tag]
                plans[tag] = plan(w["cities"], groups[tag], x, rates[other][0], z)
        cells = {
            k: convert(c, k, plans.get("joint" if k in groups["joint"] else "market16"))
            for k, c in w["cities"].items()
        }
        tape.append({**w, "plans": plans, "cities": cells})
    return tape


def gain(c):
    return -c["forecast_sign"]["J"] * c["observed_sign"]


def hindsight(w, members, tag, rank):
    cells = w["cities"]
    rows = [cells[k] for k in members if cells[k]["forecast_sign"]["J"]]
    need = sum(
        int(c["observed_sign"] > 0) - int(c["forecast_sign"]["J"] > 0) for c in rows
    )
    best = 0
    selected = []
    if tag in w["plans"]:
        for side in (-1, 1):
            order = blocks(cells, members, side, rank)
            if side * need > 0:
                selected = take(order, abs(need))
            net = 0
            for block in order:
                net += sum(gain(cells[k]) for k in block)
                best = max(best, net)
    return {
        "need": need,
        "selected": selected,
        "net": sum(gain(cells[k]) for k in selected),
        "remaining": abs(need) - len(selected),
        "best": best,
    }


def diagnose(tape, groups, tag):
    keys = groups[tag]
    parts = [k for k, ms in groups.items() if set(ms) <= set(keys)]
    records = []
    for w in tape:
        rows = [w["cities"][k] for k in keys if w["cities"][k]["forecast_sign"]["J"]]
        actual = sum(c["observed_sign"] > 0 for c in rows)
        miss = {
            a: abs(sum(c["forecast_sign"][a] > 0 for c in rows) - actual)
            for a in "J" + ARMS
        }
        records.append(
            {
                "origin": w["origin"],
                "miss": miss,
                "active": tag in w["plans"],
                "amplitude": hindsight(w, keys, tag, False),
                "rank": hindsight(w, keys, tag, True),
            }
        )
    out = {}
    for name, start in (("all", 0), ("recent", -70), ("tail", -32)):
        seq = records[start:]
        z = {
            "miss": {a: sum(r["miss"][a] for r in seq) for a in "J" + ARMS},
            "active": sum(r["active"] for r in seq),
        }
        for rule in ("amplitude", "rank"):
            sub = {
                k: sum(
                    gain(w["cities"][j])
                    for w, r in zip(tape[start:], seq, strict=True)
                    for j in r[rule]["selected"]
                    if j in groups[k]
                )
                for k in parts
            }
            z[rule] = {
                **{
                    k: sum(r[rule][k] for r in seq)
                    for k in ("net", "remaining", "best")
                },
                "subsets": sub,
            }
        out[name] = z
    return {**out, "months": records}
