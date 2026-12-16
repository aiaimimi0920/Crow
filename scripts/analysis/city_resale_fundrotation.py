"""Test the year-on-year funding mix against buyer growth on identical months."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from . import city_resale_builder as prior
from . import city_resale_flowkernel as flow
from . import city_resale_fundstep as step
from . import city_resale_pricequantile as price
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_funddiff import bounds
from .city_resale_fundlag import unique_actions

ARMS = step.ARMS
PAIRS = step.PAIRS


def growth(row):
    _, amounts, rates = row
    corners = [bounds(x, g) for x, g in zip(amounts, rates, strict=True)]
    total = sum(amounts) * 2
    return (
        Fraction(total - 2, sum(c[3] for c in corners)),
        Fraction(total + 2, sum(c[2] for c in corners)),
    )


def rotation(buyer, developer, info):
    m = date.fromisoformat(info["reference_month"] + "-01")
    if m.month < 3 or info["reference_month"] == "2023-04":
        return None
    months = (info["reference_month"], str(add_months(m, -1))[:7])
    rows = [[book.get(k) for k in months] for book in (buyer, developer)]
    if any(
        not r or not r[1] or r[0] >= info["issued_on"] for pair in rows for r in pair
    ):
        return None
    b, d = [[growth(row) for row in pair] for pair in rows]
    mix = [(x[0] / y[1], x[1] / y[0]) for x, y in zip(b, d, strict=True)]
    raw = [
        int(x > y + 1) - int(y > x + 1)
        for x, y in zip(rows[0][0][2], rows[0][1][2], strict=True)
    ]
    return (
        step.compare(*mix),
        step.compare(*b),
        step.compare(*d),
        raw[0] if raw[0] == raw[1] else 0,
    )


def rules(signal):
    if signal is None:
        return dict.fromkeys("BYPHR", 0)
    mix, b, d, raw = signal
    main = b if b == mix else 0
    return {"B": main, "Y": mix, "P": b, "H": raw, "R": main if main == -d else 0}


def decide(f, old, ticks, votes):
    a = f["A"]
    p = dict.fromkeys(ARMS, a)
    p.update(N=f["N"], D=f["D"])
    if old * a < 0 and any((x - 1000) * old > 0 for x in ticks):
        value = direction(old) * min(abs(a), abs(old))
        p.update({k: value for k, v in votes.items() if v and v * old > 0})
    return p


def replay(windows, clock, book, ids, train):
    data, (inputs, buyer, developer) = book
    out = []
    prev = {}
    for w in price.replay(windows, clock, (data, inputs), ids, train):
        t = w["origin"]
        info = clock[t]
        signal = rotation(buyer, developer, info)
        votes = {**rules(signal), "C": prior.agreement(buyer, info)}
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = decide(f, prev.get(k, 0), c["ticks"], votes)
            prev[k] = f["A"]
            cs[k] = {
                **project(c, p),
                "issued": info["issued_on"],
                "rotation": signal,
                "votes": votes,
            }
        out.append({"origin": t, "cities": cs})
    return out


def audit(rows):
    out = flow.audit(rows)
    actions = []
    months = {}
    alerts = defaultdict(list)
    gains = defaultdict(Counter)
    for w in rows:
        t = w["origin"]
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "rotation" not in head:
            continue
        m = head["year_end"]
        signal = head["rotation"]
        months[m] = signal
        if signal is None:
            continue
        votes = head["votes"]
        tag = "comparable" if votes["C"] is not None else "added"
        net = sum(
            c["observed_sign"] - c["forecast_sign"]["A"]
            for c in cells.values()
            if c["observed_sign"] and c["forecast_sign"]["A"]
        )
        for key in ("all", tag):
            alerts[key].append(({a: votes[a] for a in "BYPHR"}, direction(net)))
        for k, c in cells.items():
            f = c["forecast_sign"]
            if f["B"] != f["A"]:
                gain = f["B"] * c["observed_sign"]
                actions.append([head["issued"], k, m, m, gain, f["B"]])
                for key in ("all", tag):
                    gains[key][t] += gain
    out["funds"] = {
        "months": months,
        "actions": actions,
        "gains": dict(gains),
        "alerts": {k: prior.evaluate_votes(v) for k, v in alerts.items()},
        "drop_month": sum(gains["all"].values()) - max([0, *gains["all"].values()]),
    }
    return out


def extra_checks(stats, transfer, checks):
    flow.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        z = g["all"]
        f = z["audit"]["funds"]
        votes = f["alerts"]["all"]
        checks.pop(name + "_static")
        checks[name + "_vs_buyer"] = (
            min(z["pairs"]["B-C"]["net"], z["pairs"]["B-P"]["net"], f["drop_month"]) > 0
        )
        checks[name + "_alerts"] = votes.get("B_net", 0) > max(0, votes.get("P_net", 0))
    return {}


def reconcile(results):
    first, second = (results[k] for k in ("initial", "revision"))
    for name in ("results", "transfer"):
        for panel in first[name]:
            early, late = [
                v[name][panel]["all"]["audit"]["funds"] for v in (first, second)
            ]
            late["unique"] = unique_actions(early, late, 0)
            if panel in ("joint", "market16"):
                second["checks"][panel + "_unique"] = late["unique"]["net"] > 0
