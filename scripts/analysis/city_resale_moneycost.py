"""Pair funding-cost pressure with an observed loss of housing price momentum."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_billturn as prior
from . import city_resale_pricequantile as base
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices


def rate_interval(text):
    """Twice basis points, taking a quoted 2.1% less precisely than 2.10%."""
    whole, _, decimals = text.partition(".")
    v = int(whole + decimals.ljust(2, "0"))
    r = 10 ** (2 - len(decimals))
    return 2 * v - r, 2 * v + r


def agree(a, b):
    return a if a == b else 0


def compare(now, old):
    low, high = [sum(x[i] for x in now) - sum(x[1 - i] for x in old) for i in (0, 1)]
    return int(high < 0) - int(low > 0)


def pressure(calendar, t, issued):
    origin = date.fromisoformat(t).replace(day=1)
    m = max((k for k, (day, _) in calendar.items() if day < issued), default=None)
    if not m or m < add_months(origin, -2):
        return None, (0, 0), (0, 0)
    if m >= origin:
        raise ValueError("premature money rate")

    def quarter(lag):
        rows = [calendar.get(add_months(m, -lag - j)) for j in range(3)]
        if any(not row or row[0] >= issued for row in rows):
            return None
        return list(zip(*(row[1] for row in rows), strict=True))

    recent = quarter(0)

    def votes(lag):
        old = quarter(lag)
        if not old or not recent:
            return (0, 0)
        return tuple(compare(a, b) for a, b in zip(recent, old, strict=True))

    return str(m)[:7], votes(12), votes(3)


def change(seq):
    if len(seq) != 6:
        raise ValueError("expected six price ticks")

    def edge(values, half):
        return prod(2 * v + half for v in values)

    a, b = seq[:3], seq[3:]
    return int(edge(b, -1) > edge(a, 1)) - int(edge(b, 1) < edge(a, -1))


def breadth(cal, m, issued, cities):
    if add_months(m, -5) < min(cal):
        return None
    return sum(change(prices(cal, m, k, 6, issued)) for k in cities)


def warning(cost, momentum):
    m, annual, quarter = cost
    used, new = (direction(x or 0) for x in momentum)
    shift = agree(used, new)
    yoy = agree(*annual)
    return {
        "month": m,
        "annual": annual,
        "quarter": quarter,
        "momentum": momentum,
        "votes": {
            "B": agree(yoy, shift),
            "C": yoy,
            "Y": shift,
            "P": agree(agree(*quarter), shift),
            "H": agree(yoy, used),
        },
    }


class Study:
    ARMS = prior.Study.ARMS
    PAIRS = prior.Study.PAIRS
    audit = staticmethod(prior.audit)

    def __init__(self, public, actual):
        self.public = public
        self.actual = actual

    def replay(self, windows, clock, book, ids, train):
        pair = book[1][0][0]
        rows = base.replay(windows, clock, book, ids, train)
        for w in rows:
            t = w["origin"]
            info = clock[t]
            issued = info["issued_on"]
            m = date.fromisoformat(info["reference_month"] + "-01")
            cells = w["cities"]
            momentum = tuple(breadth(cal, m, issued, cells) for cal in pair)
            ev = warning(pressure(self.public, t, issued), momentum)
            ev["retrieved"] = pressure(self.actual, t, issued)[0] is not None
            ev["market"] = direction(
                sum(c["forecast_sign"]["A"] for c in cells.values())
            )
            ev["trailing"] = prior.trailing(pair[0], m, cells, issued)
            for k, c in cells.items():
                f = prior.decide(
                    c["forecast_pct"], ev["votes"], ev["market"], c["ticks"]
                )
                cells[k] = {**project(c, f), "credit_turn": ev}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        prior.Study.extra_checks(stats, transfer, checks)
        for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
            detail = g["all"]["audit"]["credit_turn"]
            market = detail["market"]["market"]["B"]
            checks[name + "_spaced_warning"] = (
                market.get("spaced", {}).get("net", 0) > 0
            )
            checks[name + "_without_2018"] = (
                sum(
                    v["net"]
                    for t, v in detail["ledger"].items()
                    if not t.startswith("2018-")
                )
                > 0
            )
        return {}
