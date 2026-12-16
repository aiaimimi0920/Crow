"""Freeze contract information one release ahead of the corresponding price."""

from collections import Counter, defaultdict
from datetime import date
from itertools import product
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_signeddepth as depth
from . import city_resale_spellnews as check
from .city_fold_harness import project
from .city_pmi_once import prices

ARMS = depth.ARMS
PAIRS = depth.PAIRS
SIGNING = ("北京", "深圳")


def view(data, origin, at, lag):
    end = add_months(date.fromisoformat(origin).replace(day=1), -lag)
    return depth.aligned(data, {"issued_on": at, "reference_month": str(end)[:7]})


def weak(cal, k, t, lag):
    m = add_months(date.fromisoformat(t).replace(day=1), -lag - 3)
    seq = prices(cal, m, k, 3, t)
    return prod(2 * v + 1 for v in seq) < 2000**3


def flags(actual, printed, cal, k, info):
    t = info["origin"]
    at = info["issued_on"]
    if at < t:
        raise ValueError("inverted issue dates")
    start = view(actual, t, t, 1)
    latest = view(actual, t, at, 1)
    old = view(actual, t, t, 2)
    page = view(printed, t, t, 1)
    if start["status"] == "ok" and start["published"] >= t:
        raise ValueError("late contract record")
    down = weak(cal, k, t, 1)
    signed = k in SIGNING
    early = start.get("steady") == 1 and down
    decisions = {
        "B": early and signed,
        "C": early,
        "Y": early and not signed,
        "P": signed and down and latest.get("steady") == 1,
        "H": signed and weak(cal, k, t, 2) and old.get("steady") == 1,
        "R": signed and down and page.get("steady") == 1,
    }
    return decisions, {
        "current": start["status"],
        "page": page["status"],
        "changed": start != page,
        "latest": latest["status"],
        "restated": start != latest,
        "eligible": down and start["status"] == "ok",
        "steady": start.get("steady") == 1,
    }


def replay(windows, clock, book, ids, train):
    data, (base, actual, printed) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            info = None
            if t >= "2021-07" and k in actual:
                votes, info = flags(actual[k], printed[k], base[0][0], k, clock[t])
                if a < 0:
                    p.update({arm: -a / 2 for arm, on in votes.items() if on})
            cells[k] = {
                **project(c, p),
                "activity": info,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def rotations(pool):
    if not pool:
        return []
    return [
        sum(y for j, (_, y) in enumerate(pool) if pool[(j + offset) % len(pool)][0])
        for offset in range(len(pool))
    ]


def contrast(seq):
    pool = []
    changes = defaultdict(list)
    monthly = []
    for t, c in seq:
        vote = c["activity"]
        f = c["forecast_sign"]
        y = c["observed_sign"]
        if f["A"] < 0 and vote["eligible"]:
            pool.append((vote["steady"], y))
        for arm in "BPH":
            if f[arm] != f["A"]:
                changes[arm].append([t, y])
        monthly.append(y if f["B"] != f["A"] else 0)
    return {
        "n": len(pool),
        "positions": rotations(pool),
        "calls": dict(changes),
        "late_data": sum(c["activity"]["restated"] for _, c in seq),
        "current": dict(Counter(c["activity"]["latest"] for _, c in seq)),
        "without_half": sum(monthly)
        - max([0] + [sum(monthly[j : j + 6]) for j in range(len(monthly) - 5)]),
    }


def distribution(samples):
    if not all(samples):
        return None
    nets = Counter(map(sum, product(*samples)))
    current = sum(g[0] for g in samples)
    return {
        "net": current,
        "n": nets.total(),
        "ge": sum(n for v, n in nets.items() if v >= current),
    }


def audit(rows):
    out = depth.audit(rows)
    out.pop("outside")
    by = defaultdict(list)
    for w in rows:
        for k, c in w["cities"].items():
            if c.get("activity"):
                by[k].append((w["origin"], c))
    groups = {k: contrast(seq) for k, seq in by.items()}
    out["timing"] = groups
    if all(k in groups for k in SIGNING):
        out["shifts"] = distribution([groups[k]["positions"] for k in SIGNING])
    return out


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]["audit"]
    for k in SIGNING:
        v = z["detail"][k]
        checks[k + "_survive"] = (
            min(
                v["early"]["net"], v["arms"]["B"]["net"], z["timing"][k]["without_half"]
            )
            > 0
        )
    q = z["shifts"]
    checks["shifts"] = bool(q and q["ge"] * 20 <= q["n"])
    return {}


def reconcile(result, parent):
    for scope in ("results", "transfer"):
        for name, panels in result["initial"][scope].items():
            for period in ("all", "recent"):
                before = panels[period]["audit"]
                after = result["revision"][scope][name][period]["audit"]
                prior = parent["revision"][scope][name][period]["audit"]
                for k, q in before["detail"].items():
                    if q["availability"] != after["detail"][k]["availability"]:
                        raise ValueError("different early sample")
                    if (
                        k in SIGNING
                        and after["detail"][k]["arms"]["P"]
                        != prior["detail"][k]["arms"]["C"]
                    ):
                        raise ValueError("different revision effect")
