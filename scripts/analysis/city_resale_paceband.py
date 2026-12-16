"""Compare six-month predictions with a rounding-aware envelope of quarterly speeds."""

from collections import defaultdict
from math import fsum, prod

from .city_direction import direction
from .city_resale_fanbrake import bands, inputs

ARMS = "APBCD"


def interval(x):
    def endpoint(i, offset):
        numerator = prod(2 * (1000 + j) + offset for j in x[i : i + 3]) ** 2
        return (numerator - 2000**6) * 100 / 2000**6

    return min(endpoint(i, -1) for i in range(4)), max(endpoint(i, 1) for i in range(4))


def adjust(x, f):
    low, high = interval(x)
    a = abs(f)
    h = direction(f)
    left, right = (low, high) if h > 0 else (-high, -low)
    target = max(0, min(max(a, left), right))
    size = (a + min(2 * a, target)) / 2
    p = h * size
    if p == f:
        return None
    return {
        "low": low,
        "high": high,
        "P": p,
        "B": h * min(size, a),
        "C": h * max(size, a),
        "D": -f / 2 if right < 0 else p,
    }


def replay(g, cal, stage):
    moves = {}
    for w in g["windows"]:
        ticks = inputs(cal, w, {"initial": 2, "revision": 1}[stage])
        for k, x in ticks.items():
            f = w["cities"][k]["forecast_pct"]["A"]
            if direction(f):
                record = adjust(x, f)
                if record:
                    moves.setdefault(w["origin"], {})[k] = record
    return moves


def stress(months, seq):
    years = defaultdict(list)
    for t, v in zip(months, seq, strict=True):
        years[t[:4]].append(v)
    total = fsum(seq)
    return {
        "worst_drop_year": max(
            (total - fsum(v)) / (len(seq) - len(v)) for v in years.values()
        ),
        "worst_drop_12": max(
            (total - fsum(seq[i : i + 12])) / (len(seq) - 12)
            for i in range(len(seq) - 11)
        ),
        "phase": [fsum(seq[j::6]) / len(seq[j::6]) for j in range(6)],
        "bands": [bands(seq, n) for n in (12, 24)],
    }


def summarize(rows, arm, full):
    by_month = defaultdict(list)
    groups = defaultdict(list)
    net = defaultdict(int)
    changed = hits = coverage = saved = lost = 0
    values = []
    for t, f, h, truth, y, record, alert in rows:
        new = record[arm] if record and arm != "A" else f
        flag = direction(new)
        if bool(flag) != bool(h):
            raise ValueError("coverage changed")
        coverage += int(bool(flag))
        hits += int(flag == truth)
        saved += int(flag == truth != h)
        lost += int(flag != truth == h)
        net[t[:4]] += int(flag == truth) - int(h == truth)
        value = abs(new - y)
        delta = value - abs(f - y)
        values.append(value)
        by_month[t].append(delta)
        if new != f:
            changed += 1
            groups["right" if truth == h else "wrong"].append(delta)
            if alert:
                groups["alert"].append(delta)
    stats = {
        "n": len(rows),
        "changed": changed,
        "hits": hits,
        "coverage": coverage,
        "mae": fsum(values) / len(rows),
        "saved": saved,
        "lost": lost,
        "positive_years": sum(v > 0 for v in net.values()),
    }
    for key in ("right", "wrong", "alert"):
        stats[key] = [len(groups[key]), fsum(groups[key])]
    if full and arm != "A":
        seq = [fsum(v) / len(v) for v in by_month.values()]
        stats["stress"] = stress(list(by_month), seq)
    return stats


def passed(result, arm):
    for batch in result.values():
        a, z = batch["A"], batch[arm]
        if (
            z["mae"] >= a["mae"]
            or z["hits"] < a["hits"]
            or max(z[k][1] for k in ("right", "wrong")) > 0
        ):
            return False
    s = result["all"][arm]["stress"]
    return (
        max(
            s["worst_drop_year"],
            s["worst_drop_12"],
            *s["phase"],
            *(q[1] for q in s["bands"]),
        )
        < 0
    )


def score(g, moves, prior):
    z = {"rows": moves, "results": {}, "checks": {"independent": False}}
    for tag in ("primary", "other48", "market16"):
        windows = g["windows"][0 if tag == "primary" else 19 :]
        result = z["results"][tag] = {}
        for part in ("all", "recent", "outside_bj"):
            rows = []
            for w in windows[-70:] if part == "recent" else windows:
                t = w["origin"]
                for k in g["groups"][tag]:
                    if k == "北京" and part == "outside_bj":
                        continue
                    c = w["cities"][k]
                    alert = "P" in prior.get(t, {}).get(k, {}).get("actions", "")
                    rows.append(
                        (
                            t,
                            c["forecast_pct"]["A"],
                            c["forecast_sign"]["A"],
                            c["observed_sign"],
                            c["observed_pct"],
                            moves.get(t, {}).get(k),
                            alert,
                        )
                    )
            result[part] = {a: summarize(rows, a, part == "all") for a in ARMS}
            if part != "outside_bj":
                reference = g["results"][tag][part]["scores"]["A"]
                actual = result[part]["A"]
                if (
                    reference["hits"] != actual["hits"]
                    or abs(reference["mae_pp"] - actual["mae"]) > 1e-10
                ):
                    raise ValueError("changed reference")
        z["checks"][tag + "_size"] = passed(result, "P")
        z["checks"][tag + "_direction"] = (
            passed(result, "D")
            and result["all"]["D"]["positive_years"] >= 2
            and all(
                r["D"]["hits"] > r["A"]["hits"] and r["D"]["mae"] <= r["P"]["mae"]
                for r in result.values()
            )
        )
    return z
