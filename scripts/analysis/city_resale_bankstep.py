"""Measure the newest step of annual growth on a shorter, unbroken vintage."""

from datetime import date, timedelta
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_beijing_credit import CUTS
from .city_resale_banklead import replay, summarize
from .city_resale_bankyear import outcomes


def votes(points, width):
    # Pre-scaled by two; width is one for city balances, ten for provinces.
    def bounds(side):
        loans = [
            2 * x + side * s * width
            for (x, _), s in zip(points, (1, -1, -1, 1), strict=True)
        ]
        deposits = [
            2 * y - side * s * width
            for (_, y), s in zip(points, (1, -1, -1, 1), strict=True)
        ]
        ratios = [Fraction(x, y) for x, y in zip(loans, deposits, strict=True)]

        def step(q):
            return q[0] * q[3] - q[1] * q[2]

        return step(ratios), ratios[0] - ratios[1], step(loans), step(deposits)

    low, high = bounds(-1), bounds(1)
    return [
        int(min(a, b) > 0) - int(max(a, b) < 0) for a, b in zip(low, high, strict=True)
    ]


def assess(k, book, month, at, delay, regional):
    if not month:
        return {"state": "unavailable"}
    end = date.fromisoformat(month + "-01")
    q = {"month": month}
    if end < add_months(at.replace(day=1), -2):
        return dict(q, state="stale")
    months = [add_months(end, -j) for j in (0, 12, 1, 13)]
    if any(months[-1] < cut <= end for cut in (CUTS if k == "北京" else CUTS[:-1])):
        return dict(q, state="break")
    days = timedelta(days=delay)
    if any(m not in book or book[m][0] + days >= at for m in months):
        return dict(q, state="missing")
    rows = [book[m] for m in months]
    if any(r[1] is None for r in rows):
        return dict(q, state="invalid")
    if len({r[3] for r in rows}) != 1:
        return dict(q, state="currency")
    nums = [r[1:3] for r in rows]
    return dict(
        q,
        state="ready",
        latest=str(max(r[0] for r in rows) + days),
        ratio_votes=votes(nums, 10 if regional else 1),
        annual={
            "suspect": k == "武汉"
            and any("2021-04" <= str(m)[:7] <= "2021-08" for m in months)
        },
    )


def ledgers(cities, provinces):
    city = {
        k: {m: (day, x, y, "all") for m, (day, x, y) in b.items()}
        for k, b in cities.items()
    }
    province = {
        p: {
            m: (
                date.fromisoformat(r["available"]),
                r["total"] if r["status"] == "ok" else None,
                r.get("a"),
                r["scope"],
            )
            for m, r in b.items()
        }
        for p, b in provinces.items()
    }
    return city, province


def run_steps(g, cal, stage, prior, banks, delay):
    updated = {}
    for w in g["windows"]:
        t = w["origin"]
        at = date.fromisoformat(w["issued_on"])
        for k, r in prior["rows"].get(t, {}).items():
            region = r.get("province")
            item = assess(
                region or k, banks[region or k], r.get("month"), at, delay, bool(region)
            )
            if region:
                item["province"] = region
            updated.setdefault(t, {})[k] = item
    return replay(g, cal, stage, city=updated)


def compare(z, prior):
    summarize(z)
    for tag, q in z["signal"].items():
        rows = z["audit"][tag]["ledger"]

        def before(r):
            return prior["rows"][r["origin"]][r["city"]]

        def ready(r):
            return "ratio_votes" in r

        recent = [r for r in rows if r["origin"][:7] >= "2023-03"]
        if any(ready(before(r)) for r in recent):
            raise ValueError("unexpected parent coverage")
        q["after"] = {
            "eligible": len(recent),
            "ready": outcomes([r for r in recent if ready(r)]),
            "P": outcomes([r for r in recent if "P" in r["actions"]]),
        }
        q["support"] = {}
        for key, a, b in (
            ("both", True, True),
            ("added", False, True),
            ("lost", True, False),
        ):
            sample = [r for r in rows if ready(before(r)) == a and ready(r) == b]
            q["support"][key] = {
                "n": len(sample),
                "prior": outcomes([r for r in sample if "P" in before(r)["actions"]]),
                "new": outcomes([r for r in sample if "P" in r["actions"]]),
            }
        p = q["after"]["P"]
        z["checks"]["after_" + tag] = p["net"] > 0 and p["delta"] <= 0
