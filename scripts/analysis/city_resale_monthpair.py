"""Separate relative price concessions from volume leadership in the same edition."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_signeddepth as depth
from . import city_resale_spellnews as check
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_monthly import select

ARMS = depth.ARMS
PAIRS = depth.PAIRS


def classify(used, new, u, n):
    growth = min(used) > 0
    gap = min(a - b for a, b in zip(used, new, strict=True))
    lead = growth and gap > 1
    price = u - n
    support = price > 1
    cut = price < -1
    return {
        "B": lead and support,
        "C": lead,
        "Y": lead and cut,
        "P": lead and u > 1000,
        "H": growth and support,
        "R": growth and gap > 0 and price > 0,
    }, "support" if support else "cut" if cut else "unclear"


def replay(windows, clock, book, ids, train):
    data, (base, panels) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        m = add_months(date.fromisoformat(t).replace(day=1), -2)
        current = select(panels, t, t, 2)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            info = None
            if k in current and current[k]["used"]:
                r = current[k]
                u, n = (prices(cal, m, k, 1, t)[0] for cal in base[0])
                flags, price = classify(r["used"], r["new"], u, n)
                info = {
                    "current": r["vendor"],
                    "changed": False,
                    "price": price,
                    "lead": flags["C"],
                }
                if a < 0:
                    p.update({arm: -a / 2 for arm, on in flags.items() if on})
            cells[k] = {
                **project(c, p),
                "activity": info,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def contrast(pool):
    differences = []
    monthly = []
    for t, seq in sorted(pool.items()):
        selected = [y for yes, y in seq if yes]
        if not selected:
            continue
        blind = Fraction(len(selected) * sum(y for yes, y in seq), len(seq))
        differences.append(sum(selected) - blind)
        monthly.append([t, len(seq), len(selected), sum(selected), str(blind)])
    total = sum(differences, Fraction())
    return {
        "months": monthly,
        "excess": str(total),
        "without_best": str(total - max([0, *differences])),
    }


def audit(rows):
    out = depth.audit(rows)
    out.pop("outside")
    groups = defaultdict(list)
    pool = defaultdict(list)
    for w in rows:
        t = w["origin"]
        for c in w["cities"].values():
            v = c.get("activity")
            if not v:
                continue
            y = c["observed_sign"]
            down = c["forecast_sign"]["A"] < 0
            groups["all"].append((down, y))
            if v["lead"]:
                groups[v["price"]].append((down, y))
                if down:
                    pool[t].append((v["price"] == "support", y))
    out["classes"] = {
        k: {
            "all": depth.effect([y for d, y in g]),
            "down": depth.effect([y for d, y in g if d]),
        }
        for k, g in groups.items()
    }
    out["blind"] = contrast(pool)
    out["outside_pair"] = depth.effect(
        [q for t, k, q in out["actions"]["events"] if k not in ("北京", "深圳")]
    )
    return out


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]["audit"]
    checks["outside_pair"] = z["outside_pair"]["net"] > 0
    checks["transfer_gain"] = transfer["market16"]["all"]["pairs"]["B-A"]["net"] > 0
    checks["beats_blind"] = Fraction(z["blind"]["without_best"]) > 0
    return {}
