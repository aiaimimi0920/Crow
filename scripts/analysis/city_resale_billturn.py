"""Use business loan rotation as a market warning, not a city ranking."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_pricequantile as base
from .city_credit import signal
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices


def warning(calendars, names, issued):
    day = date.fromisoformat(issued) - timedelta(days=1)
    long, bill, household = [signal(cal, day) for cal in calendars]
    month = long["month"]
    if month != bill["month"] or month != household["month"]:
        raise ValueError("unmatched credit dates")
    coeff = long.get("coefficients")
    if coeff != bill.get("coefficients"):
        raise ValueError("unmatched corporate terms")
    state = long["state"] if not coeff else "paired"
    if coeff and (
        "2020-01" <= month < "2021-03" or len({names[k] for k in coeff}) != 1
    ):
        state = "department_break"
    x, y = (long["sign"], -bill["sign"]) if state == "paired" else (0, 0)
    h = household["sign"]
    pair = x if x == y else 0
    return {
        "state": state,
        "month": month,
        "votes": {"B": pair if pair == h else 0, "C": pair, "Y": x, "P": y, "H": h},
        "evidence": [long, bill, household],
    }


def decide(f, votes, market, ticks):
    a = f["A"]
    side = direction(a)
    out = dict.fromkeys(Study.ARMS, a)
    out.update(N=f["N"], D=f["D"])
    if not side:
        return out
    used, new = (side * (v - 1000) < 0 for v in ticks)
    opposite = side == -votes["B"]
    rules = {k: v == -side and market == side and used for k, v in votes.items()}
    rules.update(
        R=opposite and market == side,
        L=opposite and used,
        T=rules["B"] and new,
    )
    out.update({k: -a / 2 for k, yes in rules.items() if yes})
    return out


def warnings(ledger, field, arm):
    groups = defaultdict(Counter)
    seen = set()
    last = -6
    for i, ev in enumerate(ledger.values()):
        anchor, vote, truth = ev[field], ev["votes"][arm], ev["truth"]
        if anchor is None:
            groups["all"].update(missing=1)
            continue
        turn = anchor * truth < 0
        issue = anchor * vote < 0
        groups["all"].update(turns=int(turn), missed=int(turn and not issue))
        first = ev["month"] not in seen
        seen.add(ev["month"])
        if not issue:
            continue
        keys = ["all", "up" if vote > 0 else "down"]
        if first:
            keys.append("once")
        if i >= last + 6:
            keys.append("spaced")
            last = i
        for key in keys:
            groups[key].update(
                n=1, gained=int(turn), lost=int(anchor == truth), net=vote * truth
            )
    return dict(groups)


def trailing(cal, month, cities, issued):
    if add_months(month, -5) < min(cal):
        return None
    return direction(
        sum(
            direction((prod(prices(cal, month, k, 6, issued)) - 10**18) / 10**16)
            for k in cities
        )
    )


def audit(rows):
    out = flow.audit(rows)
    ledger = {}
    effects = Counter()
    matched = Fraction()
    for w in rows:
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "credit_turn" not in head:
            continue
        info = head["credit_turn"]
        cs = list(cells.values())
        anchor = info["market"]
        vote = info["votes"]["B"]
        pool = [c for c in cs if c["forecast_sign"]["A"] == anchor]
        changed = [c for c in cs if c["forecast_sign"]["B"] != c["forecast_sign"]["A"]]
        net = sum(c["observed_sign"] * vote for c in changed)
        if changed:
            effects[info["month"]] += net
            matched += Fraction(
                len(changed) * vote * sum(c["observed_sign"] for c in pool), len(pool)
            )
        if len(cs) in (52, 16):
            ledger[w["origin"]] = {
                **info,
                "truth": direction(sum(c["observed_sign"] for c in cs)),
                "changed": len(changed),
                "net": net,
            }
    out["credit_turn"] = {
        "market": {
            key: {arm: warnings(ledger, key, arm) for arm in "BCYPH"}
            for key in ("market", "trailing")
        }
        if ledger
        else None,
        "ledger": ledger,
        "reports": dict(effects),
        "matched_net": float(matched),
        "drop_report": sum(effects.values()) - max([0, *effects.values()]),
    }
    return out


class Study:
    ARMS = base.ARMS + "LT"
    PAIRS = (*base.PAIRS, "L-N", "T-N", "B-L", "B-T")
    audit = staticmethod(audit)

    def __init__(self, calendars, actual, names):
        self.calendars = calendars
        self.actual = actual
        self.names = names

    def replay(self, windows, clock, book, ids, train):
        cal = book[1][0][0][0]
        rows = base.replay(windows, clock, book, ids, train)
        for w in rows:
            t = w["origin"]
            info = clock[t]
            issued = info["issued_on"]
            m = date.fromisoformat(info["reference_month"] + "-01")
            cells = w["cities"]
            ev = warning(self.calendars, self.names, issued)
            ev["retrieved"] = (
                warning(self.actual, self.names, issued)["state"] == "paired"
            )
            ev["market"] = direction(
                sum(c["forecast_sign"]["A"] for c in cells.values())
            )
            ev["trailing"] = trailing(cal, m, cells, issued)
            for k, c in cells.items():
                f = decide(c["forecast_pct"], ev["votes"], ev["market"], c["ticks"])
                cells[k] = {**project(c, f), "credit_turn": ev}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        flow.extra_checks(stats, transfer, checks)
        for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
            z = g["all"]
            detail = z["audit"]["credit_turn"]
            checks[name + "_controls"] = all(
                z["pairs"]["B-" + a]["net"] > 0 for a in "CYPHRLT"
            )
            checks[name + "_matched"] = z["pairs"]["B-A"]["net"] > detail["matched_net"]
            checks[name + "_drop_report"] = detail["drop_report"] > 0
            for period in ("all", "recent"):
                signals = g[period]["audit"]["credit_turn"]["market"]["market"]
                checks[name + "_warning_" + period] = (
                    signals["B"]["all"].get("net", 0) > 0
                )
        return {}
