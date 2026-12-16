"""Pair pre-issue weekly turnover reports with fixed city-tier candidates."""

from collections import Counter
from datetime import date
from math import fsum, prod

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_resale_flatfill import history
from .city_resale_rareshare import POOLS, winner
from .city_resale_yearmean import update


def fastest(v):
    pos = v.index(max(v))
    if min(v[pos] - x for i, x in enumerate(v) if i != pos) > 1:
        return pos + 1
    return None


def pair(rows, issued):
    visible = [r for r in rows if r["by"] < issued]
    if len(visible) < 2:
        return {"skip": "missing"}
    old, new = visible[-2:]
    info = {"ids": [old["id"], new["id"]]}
    a, b, at = map(date.fromisoformat, (old["day"], new["day"], issued))
    if (at - b).days > 14 or (at - a).days > 28:
        return {**info, "skip": "stale"}
    if not 4 <= (b - a).days <= 10:
        return {**info, "skip": "gap"}
    if "skip" in old or "skip" in new:
        return {**info, "skip": "excluded"}
    x, y = int(old["week"]), int(new["week"])
    if not (y == x + 1 or (x in (52, 53) and y == 1)):
        return {**info, "skip": "week"}
    if old["cities"] != new["cities"]:
        return {**info, "skip": "sample"}
    recent = fastest(new["yoy"])
    earlier = fastest(old["yoy"])
    weekly = fastest(new["wow"])
    lead = recent if recent == earlier else None
    return {
        **info,
        "P": lead,
        "A": recent,
        "B": lead if lead and new["yoy"][lead - 1] > 0 else None,
        "C": recent if recent == weekly else None,
    }


def candidates(paths, negative, tiers):
    if not negative <= paths.keys() or any(len(p) != 27 for p in paths.values()):
        raise ValueError("incomplete tier market")
    if len(negative) * 2 <= len(paths):
        return {}
    picked = {}
    for level in (1, 2, 3):
        scores = {
            k: sum(max(0, x - 1000) for x in p[:-3])
            for k, p in paths.items()
            if k in negative and tiers[k] == level and prod(p[-3:]) <= 1000**3
        }
        top = winner(scores)
        if len(scores) >= 2 and top:
            picked[top] = level
    return picked


def replay(g, cal, lag, source):
    pools = {k: set(g["groups"][k]) for k in POOLS}
    cities = set().union(*pools.values())
    mapping = source["mapping"]
    if (
        cities & set(HOLDOUT_CITIES)
        or pools["joint"] & pools["market16"]
        or cities != mapping["tiers"].keys()
    ):
        raise ValueError("wrong tier panel")
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        issued = w["issued_on"]
        if issued >= source["extracted_at"][:10]:
            raise ValueError("review retrieval clock")
        info = pair(source["reports"], issued)
        picked = {}
        if "skip" not in info:
            if mapping["by"] >= issued or cities != w["cities"].keys():
                raise ValueError("invalid tier mapping or prices")
            days = [add_months(m, i) for i in range(-26, 1)]
            if any(
                str(cal[d][0]) > issued or not cities <= cal[d][1].keys() for d in days
            ):
                raise ValueError("incomplete or future price")
            for members in pools.values():
                paths = {k: [cal[d][1][k] for d in days] for k in sorted(members)}
                negative = {
                    k for k in members if w["cities"][k]["forecast_sign"]["J"] < 0
                }
                picked.update(candidates(paths, negative, mapping["tiers"]))
        cells = {}
        for k, c in w["cities"].items():
            tier = picked.get(k)
            flags = ""
            if tier:
                flags = "".join(a for a in "PABC" if info[a] == tier) + "D"
            cells[k] = {**update(c, flags), "tier_pick": tier}
        tape.append({**w, "cities": cells, "tier_flow": info})
    return tape


def alignment(events):
    if not events:
        return {"shifts": [], "random_net": None, "max_other": None}
    n = len(events)
    shifts = [
        sum(row.get(events[(i + j) % n][0], 0) for i, (_, row) in enumerate(events))
        for j in range(n)
    ]
    counts = Counter(a for a, _ in events)
    expected = fsum(counts[k] * v / n for _, row in events for k, v in row.items())
    if abs(expected - fsum(shifts) / n) > 1e-10:
        raise ValueError("different null average")
    return {
        "shifts": shifts,
        "random_net": expected,
        "max_other": max(shifts[1:], default=None),
    }


def audit(seq, members):
    totals: Counter = Counter()
    by_tier = {str(t): Counter() for t in (1, 2, 3)}
    events = []
    ledger = []
    for w in seq:
        f = w["tier_flow"]
        if "skip" in f:
            continue
        gains = {}
        for k in members:
            c = w["cities"][k]
            t = c["tier_pick"]
            if not t:
                continue
            if t in gains:
                raise ValueError("multiple tier candidates")
            y = gains[t] = c["observed_sign"]
            ledger.append([w["origin"], k, t, c["flags"], y])
            for rec in (totals, by_tier[str(t)]):
                for a in c["flags"]:
                    rec[a] += y
                    rec[a + "_n"] += 1
                    rec[a + "_saved"] += int(y > 0)
                if k not in ("北京", "深圳") and "P" in c["flags"]:
                    rec["outside"] += y
        events.append((f["P"], gains))
    null = alignment(events)
    if events and null["shifts"][0] != totals["P"]:
        raise ValueError("different observed alignment")
    return {"counts": totals, "tiers": by_tier, "ledger": ledger, "null": null}
