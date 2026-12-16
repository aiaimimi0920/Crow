"""Test incremental funding information given the last same-vintage revision."""

from collections import defaultdict
from fractions import Fraction

from . import city_resale_flowbridge as prior
from . import city_resale_rolloff as rolloff
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_handoff import clocks
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def revisions(windows, data, pair, ids, train):
    stage, seq, panels = data
    if stage != "initial":
        return {}
    mapping = clocks(seq, stage)
    clock = {w["origin"]: w for w in seq["revision"]}
    other = panels["simple" if windows is panels["current"] else "joint"]
    reverse = ("revision", seq, {"joint": windows, "current": None})
    rows = rolloff.replay(other, clock, (reverse, pair), ids, train)
    old = {w["origin"]: w["cities"] for w in rows}
    return {t: old[origin] for t, origin in mapping.items()}


def choose(f, prior_d, flow):
    d = f["D"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"], A=f["A"], H=f["A"])
    side = direction(prior_d)
    if side * direction(d) != -1:
        return p
    p["Y"] = prior_d
    if flow == side:
        p["C"] = prior_d
    if direction(f["R"]) == side:
        p["P"] = f["R"]
        if flow == side:
            if f["A"] != f["R"]:
                raise ValueError("unmatched flow confirmation")
            p.update(B=f["R"], R=prior_d, H=d)
    return p


def replay(windows, clock, book, ids, train):
    data, (pair, _, _) = book
    old = revisions(windows, data, pair, ids, train)
    out = []
    for w in prior.replay(windows, clock, book, ids, train):
        t = w["origin"]
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["D"])
            p.update(N=f["N"], A=f["A"])
            tag = None
            if t in old:
                past = old[t][k]["forecast_pct"]
                p = choose(f, past["B"], c["trace"][-1])
                tag = "hold" if past["B"] != past["N"] else "raw"
            cells[k] = {**project(c, p), "source": tag}
        out.append({"origin": t, "cities": cells})
    return out


def placebo(calendar, pool):
    if len(calendar) != 144:
        raise ValueError("incomplete annual rotation")
    parts = defaultdict(list)
    totals = []
    for offset in range(12):
        outcomes = []
        for year, month, side, gain in pool:
            signal = calendar[2014 + (year - 2014 + offset) % 12, month]
            if not offset:
                parts[year, side].append((signal == side, gain))
            if signal == side:
                outcomes.append(gain)
        n = len(outcomes)
        net = sum(outcomes)
        totals.append({"n": n, "net": net, "per_action": net / n if n else None})
    expected = sum(
        Fraction(sum(v for v, _ in group) * sum(y for _, y in group), len(group))
        for group in parts.values()
    )
    return {"rotations": totals, "expected": float(expected), "eligible": len(pool)}


def audit(rows):
    result = yearly.audit(rows)
    groups = defaultdict(list)
    calendar = {}
    pool = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        year, month = int(t[:4]), int(t[5:7])
        for c in w["cities"].values():
            if not c["source"]:
                continue
            p = c["forecast_sign"]
            if p["B"] != p["D"]:
                groups[c["source"]].append(c)
            if 2014 <= year <= 2025:
                side = c["trace"][-1]
                if calendar.setdefault((year, month), side) != side:
                    raise ValueError("inconsistent monthly signal")
                if p["P"] != p["D"]:
                    pool.append((year, month, p["P"], p["P"] * c["observed_sign"]))
    if calendar and rows[0]["origin"] < "2014":
        result["placebo"] = placebo(calendar, pool)
    result["by_source"] = {tag: paired(cs, "B", "D") for tag, cs in groups.items()}
    return result


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        if "placebo" not in a["audit"]:
            continue
        for arm in "AP":
            delta = a["pairs"]["B-" + arm]
            checks[name + "_vs_" + arm] = (
                delta["net"] > 0 and delta["mae_delta_pp"] <= 0
            )
        if (
            a["pairs"]["A-N"]["net"]
            != a["pairs"]["B-N"]["net"] + a["pairs"]["H-N"]["net"]
        ):
            raise ValueError("flow split not exhaustive")
    return {}
