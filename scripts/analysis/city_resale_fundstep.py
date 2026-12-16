"""Check acceleration in adjacent release increments, not their absolute level."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_funddiff as prior
from . import city_resale_pricequantile as price
from .city_direction import direction
from .city_fold_harness import project

ARMS = prior.ARMS
PAIRS = prior.PAIRS


def interval(xs, rates):
    x, y, a, b = xs
    nx, ny = prior.bounds(x, rates[0]), prior.bounds(y, rates[1])
    top = 2 * (x - y)
    raw = 2 * (a - b)
    if min(top - 2, raw - 2, nx[2] - ny[3]) <= 0:
        return None
    return (
        (Fraction(top - 2, raw + 2), Fraction(top + 2, raw - 2)),
        ((top - 2) / (nx[3] - ny[2]), (top + 2) / (nx[2] - ny[3])),
    )


def compare(now, old):
    return int(now[0] > old[1]) - int(now[1] < old[0])


def signal(index, info):
    m = date.fromisoformat(info["reference_month"] + "-01")
    months = [str(add_months(m, -i))[:7] for i in (0, 1, 2, 12, 13, 14)]
    if m.month < 4 or {"2023-03", "2023-04"} <= set(months):
        return None
    rows = [index.get(key) for key in months]
    if any(not r or r[0] >= info["issued_on"] or not r[1] for r in rows):
        return None
    steps = []
    for i in range(2):
        seq = [
            interval(
                [rows[j + d][1][i] for j in (0, 1, 3, 4)],
                [rows[j + d][2][i] for j in (0, 1)],
            )
            for d in (0, 1)
        ]
        if None in seq:
            return None
        steps.append([compare(x, y) for x, y in zip(*seq, strict=True)])
    raw, implied = [x if x == y else 0 for x, y in zip(*steps, strict=True)]
    a, b, _, change = prior.signal(index, info)
    return raw, implied, change, a if a == b else 0


def decide(f, old, votes, ticks):
    a = f["A"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if not votes or a * old >= 0:
        return p, None
    s = direction(old)
    raw, implied, change, level = [v == s for v in votes]
    pace = raw and implied
    local = any((x - 1000) * s > 0 for x in ticks)
    flags = {
        "B": pace and local,
        "C": pace,
        "Y": raw and local,
        "P": implied and local,
        "H": change and local,
        "R": level and local,
    }
    value = s * min(abs(a), abs(old))
    p.update({arm: value for arm, yes in flags.items() if yes})
    tag = (
        "both"
        if level and pace
        else "pace"
        if pace
        else "level"
        if level
        else "neither"
    )
    return p, tag


def replay(windows, clock, book, ids, train):
    data, (inputs, index) = book
    out = []
    prev = {}
    for w in price.replay(windows, clock, (data, inputs), ids, train):
        t = w["origin"]
        votes = signal(index, clock[t])
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p, tag = decide(f, prev.get(k, 0), votes, c["ticks"])
            prev[k] = f["A"]
            cells[k] = {**project(c, p), "step": votes, "contrast": tag}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    out = flow.audit(rows)
    groups = defaultdict(Counter)
    months = {}
    gain = Counter()
    for w in rows:
        t = w["origin"]
        votes = next(iter(w["cities"].values())).get("step")
        if not votes:
            continue
        months[t] = votes
        for c in w["cities"].values():
            tag = c["contrast"]
            if tag:
                net = -c["forecast_sign"]["A"] * c["observed_sign"]
                groups[tag].update(n=1, net=net)
                if t.startswith("2021-07"):
                    groups["july_" + tag].update(n=1, net=net)
    for t, _, net in out["actions"]["events"]:
        gain[t] += net
    out["funds"] = {
        "months": months,
        "compare": dict(groups),
        "month_gain": gain,
        "without_best": sum(gain.values()) - max([0, *gain.values()]),
    }
    return out


def extra_checks(stats, transfer, checks):
    prior.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        checks[name + "_vs_level"] = g["all"]["pairs"]["B-R"]["net"] > 0
    return {}
