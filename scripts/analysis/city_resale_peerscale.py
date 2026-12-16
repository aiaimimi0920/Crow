"""Anchor magnitudes to unmodified contemporaneous, same-side peer calls."""

from math import fsum
from statistics import median

from .city_direction import direction
from .city_resale_pacebrake import era, vote
from .city_resale_pacefeedback import shift

ARMS = ("joint", "P", "H", "S", "E", "F", "B", "G")


def blend(x, center):
    return median((x / 2, (x + center) / 2, x * 1.5))


def adjust(x, others, votes):
    side = direction(x)
    same = [v for v in others if direction(v) == side]
    if not side or len(same) < 6:
        return None
    center = median(same)
    mixed = side * median(abs(v) for v in others)
    h = blend(x, center)
    wider = abs(h) > abs(x)
    fast, slow = votes
    values = {
        "joint": x,
        "P": x if wider and min(fast * side, slow * side) < 0 else h,
        "H": h,
        "S": x if wider else h,
        "E": h if wider else x,
        "F": x if wider and fast * side < 0 else h,
        "B": x / 2,
        "G": blend(x, mixed),
    }
    if any(direction(v) != side for v in values.values()):
        raise ValueError("lost direction")
    return {"same": len(same), "center": center, "votes": votes, "values": values}


def decisions(tape, cal, stage, peers):
    if len(peers) != 48:
        raise ValueError("unexpected donors")
    result = {}
    lag = {"initial": 2, "revision": 1}[stage]
    for t, issued, cells in tape:
        if t[:7] < "2013-08":
            continue
        path = [cal[shift(t, i - lag)] for i in range(-5, 1)]
        if any(str(d) > issued for d, _ in path):
            raise ValueError("late observation")
        ballots = {k: vote([row[k] for _, row in path]) for k in peers}
        counts = tuple(map(sum, zip(*ballots.values(), strict=True)))
        for k, r in cells.items():
            others = [cells[j]["joint"] for j in peers if j != k]
            own = ballots.get(k, (0, 0))
            votes = [n - v for n, v in zip(counts, own, strict=True)]
            z = adjust(r["joint"], others, votes)
            if z is not None:
                result[t, k] = z
    return result


def summarize(rows):
    z = {"n": len(rows)}
    for arm in ARMS:
        pairs = [(r["values"][arm], r["target"]) for r in rows]
        errors = [abs(x - y) for x, y in pairs]
        z[arm] = {
            "hits": sum(direction(x) == direction(y) for x, y in pairs),
            "coverage": sum(direction(x) != 0 for x, _ in pairs),
            "mae": fsum(errors) / len(rows),
            "large": sum(v > 5 for v in errors),
            "moves": sum(r["values"][arm] != r["values"]["joint"] for r in rows),
        }
    return z


def report(tape, keys, plans, truth, prior):
    rows = []
    ledger = []
    by_city = {k: [] for k in keys}
    by_month = []
    for t, _, cells in tape:
        month = []
        for k in keys:
            x = cells[k]["joint"]
            y = truth[t, k]
            values = dict.fromkeys(ARMS, x)
            if (t, k) in plans:
                info = plans[t, k]
                values = info["values"]
                ledger.append({"origin": t, "city": k, **info})
            gain = abs(y - x) - abs(y - values["P"])
            by_city[k].append(gain)
            month.append(gain)
            rows.append(
                {
                    "origin": t,
                    "target": y,
                    "values": values,
                    "opposite": direction(x) * direction(y) < 0,
                }
            )
        by_month.append(fsum(month))
    q = {
        "ledger": ledger,
        "all": summarize(rows),
        "recent": summarize(rows[-70 * len(keys) :]),
        "opposite": summarize([r for r in rows if r["opposite"]]),
    }
    for tag in ("early", "shock", "down", "end"):
        q[tag] = summarize([r for r in rows if era(r["origin"]) == tag])
    for tag in ("all", "recent", "early", "shock", "opposite"):
        if (
            q[tag]["n"] != prior[tag]["n"]
            or q[tag]["joint"]["mae"] != prior[tag]["base"]
        ):
            raise ValueError("base population changed")
    total = fsum(by_month)
    q["drop_city"] = total - max(map(fsum, by_city.values()))
    q["drop_year"] = total - max(
        fsum(by_month[i : i + 12]) for i in range(len(by_month) - 11)
    )
    return q


def passes(q):
    z = q["all"]
    return (
        z["P"]["mae"] < min(z[a]["mae"] for a in ("joint", "H", "G"))
        and z["P"]["large"] <= z["joint"]["large"]
        and min(q["drop_year"], q["drop_city"]) > 0
        and all(
            q[t]["P"]["mae"] <= q[t]["joint"]["mae"]
            for t in ("early", "shock", "down", "end", "opposite", "recent")
        )
    )
