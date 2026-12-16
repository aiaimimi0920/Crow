"""Compare record cities to contemporaneous peers before extrapolating across cities."""

from collections import defaultdict
from datetime import date
from statistics import mean

from . import city_resale_shockfade as shock
from . import city_resale_twinyear as yearly
from .city_fold_harness import project

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def snapshot(c):
    r = c.get("shock")
    return (
        c["forecast_sign"]["D"],
        r["side"] if r and r["strict"] else 0,
        bool(r and r["faded"]),
    )


def decide(f, own, peers, last):
    d = f["D"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"])
    side, record, _ = own
    if not side:
        return p
    votes = [(s, fade) for s, r, fade in peers if s == r and s]
    raw = [r for _, r, _ in peers if r]
    common = len(votes) >= 3 and all(s == -side for s, _ in votes)
    main = common and not record
    majority = 2 * sum(s == -side for s, _, _ in peers) > len(peers)
    flags = {
        "B": main,
        "A": common,
        "C": not record and len(raw) >= 3 and all(r == -side for r in raw),
        "Y": main and majority,
        "P": main and (last - 1000) * side < 0,
        "H": main and not any(fade for _, fade in votes),
        "R": main and not majority,
    }
    p.update({a: -d / 2 for a, flag in flags.items() if flag})
    return p


def replay(windows, clock, book, ids, train):
    out = []
    resale = book[1][0]
    for w in shock.replay(windows, clock, book, ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        curr = resale[m]
        if curr["public_by_day"] > info["issued_on"]:
            raise ValueError("unavailable resale month")
        states = {k: snapshot(c) for k, c in w["cities"].items()}
        cells = {}
        for k, c in w["cities"].items():
            peers = [v for u, v in states.items() if k != u]
            p = decide(c["forecast_pct"], states[k], peers, curr["ticks"][k][0])
            cells[k] = project(c, p)
        out.append({"origin": t, "cities": cells})
    return out


def compare(c, peers):
    def measure(x):
        return x["forecast_pct"]["D"]

    def hit(x):
        return int(x["forecast_sign"]["D"] == x["observed_sign"])

    def err(x):
        return abs(measure(x) - x["observed_pct"])

    def distance(x):
        return round(abs(measure(x) - measure(c)), 9)

    nearest = min(map(distance, peers))
    close = [x for x in peers if distance(x) == nearest]
    return [
        [hit(c) - mean(map(hit, group)), err(c) - mean(map(err, group))]
        for group in (peers, close)
    ]


def summary(rows):
    if not rows:
        return {}
    monthly = defaultdict(list)
    annual = defaultdict(float)
    for t, h, _ in rows:
        monthly[t].append(h)
        annual[t[:4]] += h
    return {
        "n": len(rows),
        "months": len(monthly),
        "net": sum(annual.values()),
        "monthly": mean(map(mean, monthly.values())),
        "without_two": sum(sorted(annual.values())[:-2]),
        "mae_delta_pp": mean(r[2] for r in rows),
    }


def audit(rows):
    samples = defaultdict(list)
    counts = defaultdict(int)
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = list(w["cities"].values())
        for s, name in [(-1, "down"), (1, "up")]:
            peers = [c for c in cs if snapshot(c)[:2] == (s, 0)]
            records = [c for c in cs if snapshot(c)[:2] == (s, s)]
            counts[name] += len(records)
            if peers:
                for c in records:
                    for method, pair in zip(
                        ("all", "nearest"), compare(c, peers), strict=True
                    ):
                        for group in ("both", name):
                            samples[method + "_" + group].append((t, *pair))
    return {
        **yearly.audit(rows),
        "eligible": dict(counts),
        "matched": {k: summary(v) for k, v in samples.items()},
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    matched = stats["joint"]["all"]["audit"]["matched"]
    for method in ("all", "nearest"):
        for direction in ("both", "up", "down"):
            k = method + "_" + direction
            row = matched.get(k)
            checks["matched_" + k] = (
                bool(row)
                and min(row["net"], row["monthly"], row["without_two"]) > 0
                and row["mae_delta_pp"] <= 0
            )
    return {}
