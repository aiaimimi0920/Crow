"""Test leave-one-out same-tier consensus before conditioning on weekly turnover."""

from collections import Counter

from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_resale_flatfill import history
from .city_resale_tierflow import alignment, pair
from .city_resale_yearmean import update


def decide(signs, tiers, flow):
    if sum(v < 0 for v in signs.values()) * 2 <= len(signs):
        return {}
    size = Counter(tiers[k] for k in signs)
    up = Counter(tiers[k] for k, v in signs.items() if v > 0)
    picks = {}
    for k, v in signs.items():
        if v >= 0:
            continue
        t = tiers[k]
        n = size[t] - 1
        enough = up[t] >= 2 and up[t] * 2 > n
        lead = flow.get("P") == t
        flags = ""
        if enough:
            if lead:
                flags += "P"
            if flow.get("A") == t:
                flags += "A"
            flags += "C" if "skip" in flow else "BC"
        picks[k] = (t, up[t], n, flags + ("D" if lead else ""))
    return picks


def replay(g, cal, lag, source):
    tiers = source["mapping"]["tiers"]
    a, b = (set(g["groups"][k]) for k in ("joint", "market16"))
    if a & b or a | b != tiers.keys() or set(tiers) & set(HOLDOUT_CITIES):
        raise ValueError("wrong tier panel")
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        issued = w["issued_on"]
        info = pair(source["reports"], issued)
        if info != w["tier_flow"] or issued >= source["extracted_at"][:10]:
            raise ValueError("different weekly pairing or clock")
        picks = {}
        if source["mapping"]["by"] < issued:
            if w["cities"].keys() != tiers.keys():
                raise ValueError("missing peers")
            for pool in (a, b):
                signs = {k: w["cities"][k]["forecast_sign"]["J"] for k in pool}
                picks.update(decide(signs, tiers, info))
        cells = {}
        for k, c in w["cities"].items():
            pick = picks.get(k)
            cells[k] = {
                **update(c, pick[3] if pick else ""),
                "peer": pick[:3] if pick else None,
            }
        tape.append({**w, "cities": cells})
    return tape


def audit(seq, members):
    counts: Counter = Counter()
    buckets: dict = {}
    ledger, events = [], []
    for w in seq:
        flow = w["tier_flow"]
        valid = "skip" not in flow
        gains: Counter = Counter()
        for k in members:
            c = w["cities"][k]
            if c["peer"] is None:
                continue
            tier, up, n = c["peer"]
            flags = c["flags"]
            y = c["observed_sign"]
            key = f"{tier}:{up}/{n}"
            r = buckets.setdefault(key, Counter())
            r["rows"] += 1
            r["miss"] += int(y > 0)
            r["paired"] += int(valid)
            r["paired_miss"] += int(valid and y > 0)
            r["leading_miss"] += int("D" in flags and y > 0)
            if not flags:
                continue
            ledger.append([w["origin"], w["reference_month"], k, tier, up, n, flags, y])
            if "C" in flags:
                gains[tier] += y
            for arm in flags:
                counts[arm] += y
                counts[arm + "_n"] += 1
                counts[arm + "_saved"] += int(y > 0)
                counts[arm + "_lost"] += int(y < 0)
                if tier != 1:
                    counts[arm + "_lower"] += y
                if k not in ("北京", "深圳"):
                    counts[arm + "_outside"] += y
                if (k, w["origin"][:7]) != ("广州", "2026-02"):
                    counts[arm + "_without_example"] += y
        if valid:
            events.append((flow["P"], gains))
    null = alignment(events)
    if events and null["shifts"][0] != counts["P"]:
        raise ValueError("peer alignment mismatch")
    return {"counts": counts, "buckets": buckets, "ledger": ledger, "null": null}


def overlap(a, b):
    def keys(rows, arm):
        return {(m, k) for _, m, k, _, _, _, flags, _ in rows if arm in flags}

    result = {}
    for arm in "PABCD":
        x, y = keys(a, arm), keys(b, arm)
        result[arm] = {"common": len(x & y), "distinct": len(x | y)}
    return result
