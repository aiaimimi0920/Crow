"""Test persistent volume growth using matched Friday cohorts before the last wave."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from . import city_resale_dualorigin as union
from . import city_resale_signeddepth as depth
from . import city_resale_signedrelease as early
from . import city_resale_spellnews as check
from .city_fold_harness import project
from .run_city_resale_turnspan_source import TARGETS

ARMS = depth.ARMS
PAIRS = depth.PAIRS


def cohorts(reports, day):
    start = day.replace(day=1)
    months = [add_months(start, j) for j in range(-6, 0)]
    by = defaultdict(lambda: [{} for _ in months])
    for end, ready, vendor, cities in reports:
        if ready >= day or not months[0] <= end < start:
            continue
        if end.weekday() != 4 or ready < end:
            raise ValueError("invalid week")
        month = end.replace(day=1)
        pos = months.index(month)
        offset = (add_months(month, 1) - timedelta(days=1) - end).days // 7
        for k, values in cities.items():
            g = by[k, vendor][pos]
            if offset in g:
                raise ValueError("duplicate reporting week")
            g[offset] = (values[0], end.day >= 7)
    out = {}
    for (k, vendor), seq in by.items():
        pairs = []
        for a, b in zip(seq[:3], seq[3:], strict=True):
            pairs.append(
                [
                    (b[j][0] - a[j][0], a[j][1] and b[j][1])
                    for j in sorted(a.keys() & b.keys())
                ]
            )
        if all(pairs):
            if k in out:
                raise ValueError("ambiguous provider")
            out[k] = (vendor, pairs)
    return out


def sustained(pairs, *, interior=False, weighted=False, center=False):
    means = []
    for seq in pairs:
        changes = [d for d, inside in seq if not interior or inside]
        if not changes:
            return None
        margin = sum(changes) - (0 if center else len(changes))
        means.append(Fraction(margin, 1 if weighted else len(changes)))
    return sum(means) > 0 and depth.sustained([q > 0 for q in means])


def signal(weekly, actual, cal, k, t):
    status = "unmatched"
    votes = dict.fromkeys("BCYPHR", False)
    cross = None
    clean = False
    if k in weekly:
        status, pairs = weekly[k]
        inside = sustained(pairs, interior=True)
        clean = inside is not None
        b = sustained(pairs)
        votes.update(
            B=b,
            C=bool(inside),
            Y=sustained(pairs, weighted=True),
            R=sustained(pairs, center=True),
        )
        if k in early.SIGNING:
            contract = early.view(actual[k], t, t, 1)
            if contract["status"] == "ok":
                p = contract["steady"] == 1
                votes.update(P=p, H=p and b)
                cross = f"{int(b)}{int(p)}"
    return votes, {
        "current": status,
        "changed": False,
        "inside": clean,
        "cross": cross,
        "down": k in weekly and early.weak(cal, k, t, 1),
    }


def replay(windows, clock, book, ids, train):
    data, (base, actual, reports) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        active = "2022-07" <= t < "2025-12"
        weekly = cohorts(reports, date.fromisoformat(t)) if active else {}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            info = None
            if active and k in TARGETS:
                flags, info = signal(weekly, actual, base[0][0], k, t)
                if a < 0 and info["down"]:
                    p.update({arm: -a / 2 for arm, on in flags.items() if on})
            cells[k] = {
                **project(c, p),
                "activity": info,
                "year_end": clock[t]["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    out = depth.audit(rows)
    out.pop("outside")
    groups = defaultdict(list)
    for w in rows:
        for k, c in w["cities"].items():
            if c.get("activity"):
                groups[k].append(c)
    for k, seq in groups.items():
        pairs = Counter()
        outcomes = defaultdict(list)
        candidates = []
        for c in seq:
            v = c["activity"]
            tag = v["cross"]
            if tag:
                pairs[tag] += 1
            if v["down"] and c["forecast_sign"]["A"] < 0:
                y = c["observed_sign"]
                candidates.append(y)
                if tag:
                    outcomes[tag].append(y)
        out["detail"][k].update(
            interior=sum(c["activity"]["inside"] for c in seq),
            paired=dict(pairs),
            pool=depth.effect(candidates),
            eligible={tag: depth.effect(v) for tag, v in outcomes.items()},
        )
    out["other"] = depth.effect(
        [v for t, k, v in out["actions"]["events"] if k not in early.SIGNING]
    )
    return out


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    z = stats["joint"]["all"]
    checks["other_locations"] = z["audit"]["other"]["net"] > 0
    checks["separate_locations"] = (
        transfer["market16"]["all"]["pairs"]["B-A"]["net"] > 0
    )
    checks["complete_weeks"] = z["scores"]["C"]["hits"] > z["scores"]["A"]["hits"]
    return {}
