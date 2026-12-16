"""Filter the existing dual-outlier interventions without touching their clocks."""

from collections import Counter
from fractions import Fraction
from math import comb
from statistics import median

from .city_resale_yearmean import update


def measures(cs, pool, k, a, sign):
    own = cs[k]["forecast_pct"][a]
    peers = [
        abs(cs[u]["forecast_pct"][a])
        for u in pool
        if u != k and cs[u]["forecast_sign"][a] == sign
    ]
    if len(peers) < 8 or sign * own <= 0:
        return None
    x = abs(own)
    return sum(y <= x for y in peers), len(peers), x < median(peers)


def flags(peer, old, x, baseline):
    if peer is None:
        raise ValueError("missing outlier peers")
    p = peer[2]
    a = len(old) == 12 and all(old) and x < median(map(abs, old))
    yes = p, a, p and a, True, baseline is not None and baseline[2]
    return "".join(a for a, ok in zip("PABCD", yes, strict=True) if ok)


def replay(g):
    tape = []
    pools = {
        k: set(g["groups"][a]) for a in ("joint", "market16") for k in g["groups"][a]
    }
    for i, w in enumerate(g["windows"]):
        cells = {}
        for k, c in w["cities"].items():
            h = c["forecast_sign"]["J"]
            actions = ""
            ranking = None
            if "P" in c["flags"]:
                peer, base = [measures(w["cities"], pools[k], k, a, h) for a in "JN"]
                before = g["windows"][max(19, i - 12) : i]
                if any(z["issued_on"] >= w["issued_on"] for z in before):
                    raise ValueError("late old forecast")
                old = [z["cities"][k]["forecast_pct"]["J"] for z in before]
                actions = flags(peer, old, abs(c["forecast_pct"]["J"]), base)
                ranking = list(peer[:2])
            result = update(c, actions)
            if result["forecast_pct"]["C"] != c["forecast_pct"]["P"]:
                raise ValueError("outlier changed")
            cells[k] = {**result, "standing": ranking}
        tape.append({**w, "cities": cells})
    return tape


def distribution(gains, n):
    counts = Counter(gains)
    mass: Counter = Counter()
    for i in range(min(counts[1], n) + 1):
        for j in range(min(counts[-1], n - i) + 1):
            ways = comb(counts[1], i) * comb(counts[-1], j) * comb(counts[0], n - i - j)
            if ways:
                mass[i - j] += ways
    if mass.total() != comb(len(gains), n):
        raise ValueError("incomplete draw distribution")
    return mass


def tail(rows):
    parts = []
    actual = sum(r["gain"] for r in rows if r["selected"])
    for h in (1, -1):
        side = [r for r in rows if r["sign"] == h]
        parts.append(
            distribution([r["gain"] for r in side], sum(r["selected"] for r in side))
        )
    a, b = parts
    wins = sum(x * y for i, x in a.items() for j, y in b.items() if i + j >= actual)
    return [wins, a.total() * b.total()]


def ceiling(rows, rank):
    at: Counter = Counter()
    for r in rows:
        x = Fraction(*r["standing"]) if rank else r["size"]
        at[x] += r["gain"]
    best = current = 0
    for x in sorted(at):
        current += at[x]
        best = max(best, current)
    return best


def audit(seq, members):
    rows = []
    by_city: Counter = Counter()
    for w in seq:
        for k, c in w["cities"].items():
            if k not in members or c["standing"] is None:
                continue
            h = c["forecast_sign"]["J"]
            v = -h * c["observed_sign"]
            f = c["forecast_pct"]
            err = abs(f["P"] - c["observed_pct"]) - abs(f["J"] - c["observed_pct"])
            selected = "P" in c["flags"]
            if selected:
                by_city[k] += v
            rows.append(
                {
                    "origin": w["origin"],
                    "issued": w["issued_on"],
                    "city": k,
                    "sign": h,
                    "size": abs(f["J"]),
                    "standing": c["standing"],
                    "gain": v,
                    "error_change": err,
                    "selected": selected,
                }
            )
    cohorts = {}
    for key, part in [
        ("all", rows),
        ("without_bs", [r for r in rows if r["city"] not in ("北京", "深圳")]),
    ]:
        cohorts[key] = {
            "net": sum(r["gain"] for r in part if r["selected"]),
            "error_change": sum(r["error_change"] for r in part),
            "size_max": ceiling(part, False),
            "rank_max": ceiling(part, True),
            "tail": tail(part),
        }
    return {**cohorts, "by_city": dict(by_city), "rows": rows}
