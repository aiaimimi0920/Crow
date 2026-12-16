"""Separate synchronized funding warnings from those using an older release."""

from collections import Counter, defaultdict

from . import city_resale_carryimpulse as prior
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def classify(stamp, m):
    if not stamp:
        return "missing"
    if stamp[1] > m:
        return "newer"
    return "same" if stamp[1] == m else "older"


def split(f, mode):
    d = f["D"]
    if mode == "missing" and (f["C"] != d or f["Y"] != d):
        raise ValueError("unmatched impulse")
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"], C=f["C"], Y=f["Y"])
    if mode == "same":
        p.update(B=f["C"], P=f["Y"])
        if p["B"] != d:
            p["H"] = -d / 2
    else:
        p["A"] = f["C"]
    return p


def replay(windows, clock, book, ids, train):
    prev = {}
    rows = []
    for w in prior.replay(windows, clock, book, ids, train):
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            mode = classify(c["consecutive"], c["year_end"])
            p = split(f, mode)
            if (
                k in prev
                and c["forecast_sign"]["D"] * prev[k]["forecast_sign"]["D"] < 0
            ):
                p["R"] = prev[k]["forecast_pct"]["D"]
            cells[k] = {**project(c, p), "mode": mode}
        prev = w["cities"]
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    result = yearly.audit(rows)
    modes = Counter()
    changed = defaultdict(list)
    cases = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        modes[next(iter(w["cities"].values()))["mode"]] += 1
        for k, c in w["cities"].items():
            p = c["forecast_sign"]
            if p["C"] != p["D"]:
                if (p["A"] == p["D"]) == (p["B"] == p["D"]):
                    raise ValueError("invalid action split")
                m = c["year_end"]
                tag = c["mode"]
                changed[tag].append(c)
                cases.append([m, k, tag, p["C"], p["C"] * c["observed_sign"]])
    return {
        **result,
        "modes": dict(modes),
        "cases": cases,
        "changed": {k: paired(cs, "C", "D") for k, cs in changed.items()},
    }


def reconcile(initial, revision, arm):
    def keyed(rows):
        out = {}
        for m, k, tag, side, y in rows:
            if "2013-04" <= m <= "2026-02" and (arm == "C" or tag == "same"):
                if (m, k) in out:
                    raise ValueError("duplicate price month")
                out[m, k] = side, y
        return out

    early = keyed(revision)
    late = keyed(initial)
    parts = defaultdict(list)
    for k in sorted(early.keys() | late.keys()):
        a, ya = early.get(k, (0, 0))
        b, yb = late.get(k, (0, 0))
        tag = (
            "revision_only"
            if not b
            else "initial_only"
            if not a
            else "same"
            if a == b
            else "opposite"
        )
        parts[tag].append((ya, yb))
    return {
        tag: {
            "n": len(vals),
            "revision_net": sum(a for a, b in vals),
            "initial_net": sum(b for a, b in vals),
            "changed_result": sum(a != b for a, b in vals) if tag == "same" else None,
        }
        for tag, vals in parts.items()
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        for side in ("rise", "fall"):
            z = a["audit"]["slices"][side]
            checks[name + "_" + side + "_vs_D"] = z["B"]["net"] >= z["D"]["net"]
        if a["scores"]["C"]["hits"] - a["scores"]["D"]["hits"] != sum(
            v["net"] for v in a["audit"]["changed"].values()
        ):
            raise ValueError("unreconciled impulse total")
    return {}
