"""Distinguish three flat prints from an arithmetic tie with geometric drift."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import scores
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDLHQFCW"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def certain(seq):
    unit = 2000 ** len(seq)
    if prod(2 * v - 1 for v in seq) > unit:
        return 1
    if prod(2 * v + 1 for v in seq) < unit:
        return -1
    return 0


def poll(signs):
    if not signs:
        return 0
    counts = Counter(signs)
    return next((s for s in (-1, 1) if 3 * counts[s] >= 2 * len(signs)), 0)


def ballot(peers, m, at):
    def sides(n):
        if add_months(m, 1 - n) < min(peers):
            return []
        return [
            direction(prod(prices(peers, m, k, n, at)) - 1000**n)
            for k in peers[m]["ticks"]
        ]

    last = sides(1)
    if len(last) not in (16, 52):
        raise ValueError("unexpected market panel")
    q = poll(sides(3))
    h = poll(sides(6))
    return q if q * sum(last) > 0 else 0, q, poll(last), h if h * sum(last) > 0 else 0


def apply(n, ticks, votes, prior):
    if len(ticks) != 3:
        raise ValueError("incomplete quarter")
    s = direction(n)
    b, d, l, h = votes
    tie = sum(ticks) == 3000
    flags = {
        "B": b,
        "D": d,
        "L": l,
        "H": h,
        "Q": prior,
        "F": b if not s else 0,
        "C": b if s else 0,
    }
    out = dict.fromkeys(ARMS, n)
    if tie or not certain(ticks):
        for arm, v in ({"W": b, **flags} if tie else {"W": b}).items():
            if v and s != v:
                out[arm] = -n / 2 if s else v / 10
    return out


def split(c, p):
    # Keep the original paired-study coverage contract. Evaluate new calls separately.
    n = c["forecast_pct"]["N"]
    if direction(n):
        return project(c, p)
    return {**project(c, dict.fromkeys(ARMS, n)), "expanded": project(c, p)}


def replay(windows, clock, book, ids, train):
    own, peers = book
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        votes = ballot(peers, m, at)
        cells = {}
        for k, c in w["cities"].items():
            ticks = prices(own, m, k, 3, at)
            prior = 0
            if add_months(m, -5) >= min(own):
                prior = direction(
                    prod(prices(own, add_months(m, -3), k, 3, at)) - 10**9
                )
            p = apply(c["forecast_pct"]["N"], ticks, votes, prior)
            cells[k] = {**split(c, p), "ticks": ticks}
        out.append({"origin": t, "cities": cells})

    # Outcome sensitivity is attached only after all forecasts are complete.
    for w in out:
        end = add_months(date.fromisoformat(w["origin"]).replace(day=1), 6)
        for k, c in w["cities"].items():
            if sum(c["ticks"]) == 3000:
                c["robust"] = certain(prices(own, end, k, 6))
    return out


def audit(rows):
    groups = defaultdict(list)
    events = []
    expanded = []
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            trial = c.get("expanded", c)
            expanded.append(trial)
            if "robust" not in c:
                continue
            ticks = c["ticks"]
            base = c["forecast_sign"]["N"]
            candidate = trial["forecast_sign"]["B"]
            kind = "flat" if min(ticks) == 1000 else "cancel"
            for name in (
                kind,
                t[:4],
                "last_" + str(direction(ticks[-1] - 1000)),
                "robust" if c["robust"] else "sensitive",
            ):
                groups[name].append(trial)
            if not base or base != candidate:
                events.append(
                    [t, k, kind, base, candidate, c["observed_sign"], c["robust"]]
                )

    def summary(cs):
        return {
            **paired(cs, "B", "N"),
            "truth": dict(Counter(c["observed_sign"] for c in cs)),
            "base": sum(c["forecast_sign"]["N"] == c["observed_sign"] for c in cs),
            "reported": sum(c["forecast_sign"]["B"] != 0 for c in cs),
        }

    return {
        "by": {key: summary(cs) for key, cs in groups.items()},
        "events": events,
        "with_fills": {a: scores(expanded, a) for a in ARMS},
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "LHQFW":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for label, panel in (stats | transfer).items():
        for period in ("all", "recent"):
            section = panel[period]
            baseline = section["scores"]["N"]
            trial = section["audit"]["with_fills"]
            b = trial["B"]
            checks[f"expanded_{label}_{period}"] = (
                b["hits"] > baseline["hits"]
                and b["directional_n"] >= baseline["directional_n"]
                and b["mae_pp"] <= baseline["mae_pp"]
                and all(b[k] >= baseline[k] for k in ("up_recall", "down_recall"))
            )
    filled = g["audit"]["with_fills"]
    checks["expanded_controls"] = all(
        filled["B"]["hits"] > filled[a]["hits"] for a in "DLHQFW"
    )
    by = g["audit"]["by"]
    checks["robust"] = by.get("robust", {}).get("net", 0) > 0
    checks["omit_year"] = filled["B"]["hits"] - filled["N"]["hits"] > max(
        (v["net"] for k, v in by.items() if k.isdigit()), default=0
    )
    return {}
