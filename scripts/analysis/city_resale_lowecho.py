"""Counter-market price increases during an annual contraction."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_modelclash import align
from .city_reversal_metrics import paired

ARMS = "PFRDSTQH"
PAIRS = tuple(a + "-L" for a in ARMS) + tuple("P-" + a for a in "BNJK") + ("L-B",)


def months(cal, m, at):
    start = min(cal)
    if m < start:
        return []
    rows = [cal[add_months(m, j)] for j in range(-26, 1) if add_months(m, j) >= start]
    if any(r["public_by_day"] > at for r in rows):
        raise ValueError("unpublished prices")
    keys = rows[-1]["ticks"].keys()
    if len(keys) < 2 or any(r["ticks"].keys() != keys for r in rows):
        raise ValueError("different peer sets")
    return [(r["ticks"], sum(x[0] < 1000 for x in r["ticks"].values())) for r in rows]


def signal(path, k):
    if not path:
        return {"year": None, "ready": False, "flags": ""}
    pts, n = path[-1]
    now, y = pts[k][:2]
    size = len(pts) - 1
    peers = n - int(now < 1000)
    weak = 3 * peers >= 2 * size
    ready = len(path) == 27
    result = {"year": y, "last": now, "peers_down": peers, "ready": ready, "flags": ""}
    if y >= 1000 or not ready:
        return result
    old = [n for ticks, n in path[:-3] if ticks[k][0] > 1000]
    count = sum(3 * n >= 2 * size for n in old)
    up = now > 1000
    flags = {
        "P": weak and up and count > 0,
        "F": weak and up,
        "R": up and count > 0,
        "D": up,
        "S": weak and count > 0,
        "T": weak and up and bool(old),
        "Q": weak and up and count >= 2,
    }
    return {
        **result,
        "rises": len(old),
        "echo": count,
        "flags": "".join(a for a, v in flags.items() if v),
    }


def replay(rows, cal):
    seq, tape = [], []
    for w in rows:
        path = months(
            cal, date.fromisoformat(w["reference_month"] + "-01"), w["issued_on"]
        )
        cities = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            value = f["L"]
            p = dict.fromkeys(ARMS, value)
            if value < 0:
                x = signal(path, k)
                p.update(dict.fromkeys(x["flags"], -value / 2))
                if "P" in x["flags"]:
                    p["H"] = value / 2
                tape.append(
                    {
                        "origin": w["origin"],
                        "city": k,
                        "truth": c["observed_sign"],
                        "pct": c["observed_pct"],
                        "baseline": value,
                        **x,
                    }
                )
            cities[k] = project(c, {**p, **{a: f[a] for a in "LBNJK"}})
        seq.append({**w, "cities": cities})
    return seq, tape


def totals(tape):
    return {
        "n": len(tape),
        "up": sum(e["truth"] > 0 for e in tape),
        "down": sum(e["truth"] < 0 for e in tape),
        "strong": sum(e["pct"] >= 1 for e in tape),
    }


def funnel(tape):
    low = [e for e in tape if e["year"] is not None and e["year"] < 1000]
    full = [e for e in low if e["ready"]]
    by_month = defaultdict(list)
    for e in full:
        if "F" in e["flags"]:
            by_month[e["origin"]].append(e)
    expected = Fraction()
    mixed = 0
    for group in by_month.values():
        n = sum("P" in e["flags"] for e in group)
        expected += Fraction(n * sum(e["truth"] for e in group), len(group))
        mixed += 0 < n < len(group)
    return {
        "negative": totals(tape),
        "no_table": totals([e for e in tape if e["year"] is None]),
        "low": totals(low),
        "short": totals([e for e in low if not e["ready"]]),
        "ready": totals(full),
        **{a: totals([e for e in full if a in e["flags"]]) for a in "DFP"},
        "expected": float(expected),
        "mixed": mixed,
    }


def cross(main, simple, tape):
    joint = set()
    cells = []
    for w, v in zip(main, simple, strict=True):
        if w["cities"].keys() != v["cities"].keys():
            raise ValueError("unmatched cities")
        align(w, v)
        for k, c in w["cities"].items():
            if c["forecast_pct"]["L"] < 0 and v["cities"][k]["forecast_pct"]["L"] < 0:
                joint.add((w["origin"], k))
                cells.append(c)
    if not joint.issubset({(e["origin"], e["city"]) for e in tape}):
        raise ValueError("missing shared calls")
    out = {"paired": paired(cells, "P", "L")}
    for key, flag in (("both", True), ("only_main", False)):
        records = [e for e in tape if ((e["origin"], e["city"]) in joint) == flag]
        out[key] = {
            tag: funnel([e for e in records if e["origin"] >= start])
            for tag, start in (
                ("all", main[0]["origin"]),
                ("last32", main[-32]["origin"]),
            )
        }
    return out
