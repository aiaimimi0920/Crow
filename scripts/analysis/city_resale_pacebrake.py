"""Pause dated magnitude adjustments on contrary cross-city price changes."""

from collections import defaultdict
from math import fsum, prod

from .city_resale_pacefeedback import shift

ARMS = "RPABCDL"


def sign(x):
    return int(x > 0) - int(x < 0)


def vote(ticks):
    if len(ticks) != 6:
        raise ValueError("two quarters required")

    def interval(q):
        return tuple(prod(2 * v + h for v in q) ** (3 // len(q)) for h in (-1, 1))

    def compare(n):
        low, high = interval(ticks[-n:])
        before, after = interval(ticks[-n - 3 : -n])
        return int(low > after) - int(high < before)

    return compare(1), compare(3)


def totals(cal, t, day, lag, peers):
    if len(peers) != 48:
        raise ValueError("unexpected donor cities")
    path = [cal[shift(t, i - lag)] for i in range(-6, 1)]
    if any(str(d) > day for d, _ in path):
        raise ValueError("price not yet published")
    ballots = {}
    for city in peers:
        ticks = [v[city] for _, v in path]
        ballots[city] = (*vote(ticks[1:]), *vote(ticks[:-1]))
    return tuple(map(sum, zip(*ballots.values(), strict=True))), ballots


def signals(batch, city):
    counts, ballots = batch
    own = ballots.get(city, (0, 0, 0, 0))
    return [x - y for x, y in zip(counts, own, strict=True)]


def keep(votes, side):
    if side not in (-1, 1):
        raise ValueError("nonzero correction required")
    fast, slow, old_fast, old_slow = [v * side for v in votes]
    mask = (
        True,
        min(fast, slow) >= 0,
        fast >= 0,
        slow >= 0,
        max(fast, slow) >= 0,
        min(fast, slow) > 0,
        min(old_fast, old_slow) >= 0,
    )
    return "".join(a for a, ok in zip(ARMS, mask, strict=True) if ok)


def era(t):
    year = t[:4]
    if year < "2020":
        return "early"
    if year < "2022":
        return "shock"
    return "down" if year < "2026" else "end"


def ledger(prior, by_month):
    result = []
    for r in prior["ledger"]:
        delta = r["delta"]["R"]
        gain = r["gain"]["R"]
        if not delta:
            if gain:
                raise ValueError("changed error without adjustment")
            continue
        t, k = r["origin"], r["city"]
        votes = signals(by_month[t], k)
        side = sign(delta)
        result.append(
            {
                "origin": t,
                "city": k,
                "speed": r["speed"],
                "side": side,
                "opposite": r["opposite"],
                "votes": votes,
                "keep": keep(votes, side),
                "gain": gain,
            }
        )
    return result


def summarize(rows, ref):
    n = ref["n"]
    groups = defaultdict(list)
    for r in rows:
        groups[era(r["origin"]), r["speed"], r["side"]].append(r)
    random = (
        fsum(
            fsum(r["gain"] for r in g) * sum("P" in r["keep"] for r in g) / len(g)
            for g in groups.values()
        )
        / n
    )
    out = {"n": n, "base": ref["base"], "random_gain": random}
    for arm in ARMS:
        stopped = [r["gain"] for r in rows if arm not in r["keep"]]
        gain = fsum(r["gain"] for r in rows if arm in r["keep"]) / n
        out[arm] = {
            "kept": len(rows) - len(stopped),
            "gain": gain,
            "mae": ref["base"] - gain if ref["base"] is not None else None,
            "avoided": sum(v < 0 for v in stopped),
            "lost": sum(v > 0 for v in stopped),
            "saved": -fsum(v for v in stopped if v < 0),
            "cost": fsum(v for v in stopped if v > 0),
        }
    if out["R"]["gain"] != ref["R"]["gain"]:
        raise ValueError("changed feedback score")
    return out


def report(prior, by_month, origins, keys):
    rows = ledger(prior, by_month)
    q = {"ledger": rows}
    subsets = defaultdict(list)
    for r in rows:
        subsets[era(r["origin"])].append(r)
        if r["origin"][:7] >= "2020-07":
            subsets["recent"].append(r)
        if r["opposite"]:
            subsets["opposite"].append(r)
    subsets["all"] = rows
    for tag in ("all", "early", "shock", "down", "end", "recent", "opposite"):
        q[tag] = summarize(subsets[tag], prior[tag])
    cities = defaultdict(list)
    months = defaultdict(list)
    for r in rows:
        if "P" in r["keep"]:
            cities[r["city"]].append(r["gain"])
            months[r["origin"]].append(r["gain"])
    seq = [fsum(months[t]) for t in origins]
    total = fsum(seq)
    q["drop_city"] = total - max(fsum(cities[k]) for k in keys)
    q["drop_year"] = total - max(fsum(seq[i : i + 12]) for i in range(len(seq) - 11))
    return q


def passes(q):
    z = q["all"]
    return (
        z["P"]["gain"] > max(0, z["R"]["gain"], z["random_gain"])
        and min(q["drop_year"], q["drop_city"]) > 0
        and all(
            q[t]["P"]["gain"] >= 0
            for t in ("early", "shock", "down", "end", "opposite", "recent")
        )
    )
