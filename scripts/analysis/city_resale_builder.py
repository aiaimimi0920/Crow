"""Compare developer funding turns with buyer funding, without backfilling gaps."""

from collections import Counter
from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_fundlag as lag
from . import city_resale_fundstep as step
from . import city_resale_pricequantile as price
from .city_direction import direction
from .city_fold_harness import project

ARMS = step.ARMS + "LT"
PAIRS = lag.PAIRS


def agreement(index, info):
    votes = step.signal(index, info)
    if votes is None:
        return None
    return votes[0] if votes[0] == votes[1] else 0


def decide(f, old, ticks, buyer, developer, variants):
    a = f["A"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if old * a >= 0 or not any((v - 1000) * old > 0 for v in ticks):
        return p
    s = direction(old)
    both = buyer is not None and developer is not None
    dev = both and developer == s
    buy = buyer == s
    flags = {
        "B": dev,
        "C": buy,
        "Y": dev and buy,
        "P": both and (dev or buy),
        "H": dev and buyer != -s,
        "R": dev and buyer == 0,
        "L": buyer is not None and variants[0] == s,
        "T": buyer is not None and variants[1] == s,
    }
    value = s * min(abs(a), abs(old))
    p.update({arm: value for arm, yes in flags.items() if yes})
    return p


def replay(windows, clock, book, ids, train):
    data, (inputs, buyer, developer, variants) = book
    out = []
    prev = {}
    for w in price.replay(windows, clock, (data, inputs), ids, train):
        t = w["origin"]
        info = clock[t]
        b, d = (agreement(index, info) for index in (buyer, developer))
        scenarios = (
            [agreement(index, info) for index in variants] if d is None else [d, d]
        )
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = decide(f, prev.get(k, 0), c["ticks"], b, d, scenarios)
            prev[k] = f["A"]
            cells[k] = {
                **project(c, p),
                "issued": info["issued_on"],
                "signals": (b, d, *scenarios),
            }
        out.append({"origin": t, "cities": cells})
    return out


def evaluate_votes(samples):
    out = Counter()
    for votes, actual in samples:
        out["months"] += 1
        if not actual:
            out["neutral"] += 1
            continue
        out["up" if actual > 0 else "down"] += 1
        for name, vote in votes.items():
            out[name + "_n"] += int(bool(vote))
            out[name + "_net"] += vote * actual
            out[name + "_right"] += int(vote == actual)
    return dict(out)


def lead(clocks, buyer, developer):
    """Post-hoc only. Never pass the next release to the forecast function."""
    samples = []
    last = 0
    for info in clocks:
        m = date.fromisoformat(info["reference_month"] + "-01")
        next_month = str(add_months(m, 1))[:7]
        b, d = (agreement(index, info) for index in (buyer, developer))
        if b:
            last = b
        if None in (b, d) or next_month not in buyer:
            continue
        ready = buyer[next_month][0]
        if ready <= info["issued_on"]:
            continue
        target = agreement(
            buyer,
            {
                "reference_month": next_month,
                "issued_on": str(date.fromisoformat(ready) + timedelta(days=1)),
            },
        )
        if target is not None:
            samples.append(({"developer": d, "buyer": b, "carry": last}, target))
    return {
        "all": evaluate_votes(samples),
        "both": evaluate_votes(
            [(v, y) for v, y in samples if v["developer"] and v["buyer"]]
        ),
    }


def audit(rows):
    out = flow.audit(rows)
    samples = []
    actions = []
    months = {}
    for w in rows:
        cs = w["cities"].values()
        head = next(iter(cs))
        if "signals" not in head:
            continue
        m = head["year_end"]
        b, d, table, text = head["signals"]
        months[m] = [b, d, table, text]
        if None not in (b, d):
            net = sum(
                c["observed_sign"] - c["forecast_sign"]["A"]
                for c in cs
                if c["observed_sign"] and c["forecast_sign"]["A"]
            )
            samples.append(({"developer": d, "buyer": b}, direction(net)))
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            if f["B"] != f["A"]:
                actions.append(
                    [head["issued"], k, m, m, f["B"] * c["observed_sign"], f["B"]]
                )
    gains = Counter()
    for t, _, net in out["actions"]["events"]:
        gains[t] += net
    out["funds"] = {
        "months": months,
        "actions": actions,
        "without_best": sum(gains.values()) - max([0, *gains.values()]),
        "alerts": evaluate_votes(samples),
        "opposed": evaluate_votes(
            [(v, y) for v, y in samples if v["developer"] * v["buyer"] < 0]
        ),
    }
    return out


def extra_checks(stats, transfer, checks):
    flow.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        z = g["all"]
        funds = z["audit"]["funds"]
        v = funds["alerts"]
        checks.pop(name + "_static")
        checks[name + "_developer"] = (
            min(z["pairs"]["B-C"]["net"], funds["without_best"]) > 0
        )
        checks[name + "_alerts"] = v.get("developer_net", 0) > max(
            0, v.get("buyer_net", 0)
        )
    return {}


def reconcile(results, clocks, buyer, developer):
    first, second = (results[s] for s in ("initial", "revision"))
    first["lead"] = lead(clocks, buyer, developer)
    v = first["lead"]["all"]
    first["checks"]["buyer_lead"] = v.get("developer_net", 0) > max(
        0, v.get("buyer_net", 0), v.get("carry_net", 0)
    )
    for name in ("results", "transfer"):
        for panel in first[name]:
            early, late = [
                r[name][panel]["all"]["audit"]["funds"] for r in (first, second)
            ]
            late["unique"] = lag.unique_actions(early, late, 0)
            if panel in ("joint", "market16"):
                second["checks"][panel + "_unique"] = late["unique"]["net"] > 0
