"""Outcome-only decomposition of the timing and ranking of rebound warnings."""

from collections import Counter, defaultdict
from fractions import Fraction
from itertools import groupby
from statistics import mean


def top(rows, n):
    """Expected gain at a fixed budget, splitting any boundary tie uniformly."""
    if not 0 <= n <= len(rows):
        raise ValueError("invalid budget")
    value = Fraction()
    best = running = 0
    for _, subset in groupby(sorted(rows, reverse=True), key=lambda r: r[0]):
        signs = [r[1] for r in subset]
        take = min(n, len(signs))
        value += Fraction(take * sum(signs), len(signs))
        n -= take
        running += sum(signs)
        best = max(best, running)
    return float(value), best


def concordance(rows):
    pos = [v for v, y in rows if y > 0]
    neg = [v for v, y in rows if y < 0]
    if not pos or not neg:
        return None
    return sum((a > b) + 0.5 * (a == b) for a in pos for b in neg) / (
        len(pos) * len(neg)
    )


def diagnostics(seq, members):
    counts: Counter = Counter()
    buckets = defaultdict(Counter)
    rates = defaultdict(list)
    ledger = []
    for w in seq:
        cells = [w["cities"][k] for k in members]
        down = [c for c in cells if c["forecast_sign"]["J"] < 0]
        active = [c for c in down if c["rebound"]]
        rises = sum(c["observed_sign"] > 0 for c in cells)
        tag = "majority" if rises * 2 > len(cells) else "minority_or_tie"
        missed = sum(c["observed_sign"] > 0 for c in down)
        counts.update(down=len(down), missed=missed)
        buckets[tag].update(missed=missed, months=1)
        if not active:
            continue
        if len(active) != len(down):
            raise ValueError("inconsistent score coverage")
        signs = [c["observed_sign"] for c in active]
        moved = [c for c in active if "P" in c["flags"]]
        net = sum(c["observed_sign"] for c in moved)
        for counter in (counts, buckets[tag]):
            counter.update(
                scored=len(active),
                scored_misses=missed,
                actions=len(moved),
                rescued=sum(c["observed_sign"] > 0 for c in moved),
                net=net,
            )
        counts["scored_months"] += 1
        counts["perfect_city"] += sum(sorted(signs, reverse=True)[: len(moved)])
        ranked = []
        for key, column in (("model", "score"), ("J", 0), ("mass", 4)):
            rows = [
                (r["score"] if column == "score" else r["x"][column], y)
                for r, y in zip((c["rebound"] for c in active), signs, strict=True)
            ]
            auc = concordance(rows)
            if auc is not None:
                rates["auc_" + key].append(auc)
            known, best = top(rows, missed)
            counts["known_count_" + key] += known
            counts["best_prefix_" + key] += best
            if key == "model":
                ranked = [known, best]
        for i, a in enumerate("PABCD"):
            ps = [c["rebound"]["p"][i] for c in active]
            rates["share_mae_" + a].append(abs(mean(ps) - missed / len(signs)))
            rates["brier_" + a].append(
                mean((p - (y > 0)) ** 2 for p, y in zip(ps, signs, strict=True))
            )
        ledger.append([w["origin"], len(active), missed, len(moved), net, *ranked])
    counts["mixed"] = len(rates["auc_model"])
    return {
        "counts": counts,
        "buckets": buckets,
        "averages": {k: mean(v) if v else None for k, v in rates.items()},
        "ledger": ledger,
    }
