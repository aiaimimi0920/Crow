"""Use identical price clocks and province exclusions under four ranking scales."""

from fractions import Fraction
from math import fsum, prod
from random import Random

from src.analysis.six_month.contracts import add_months

from .city_resale_breadthsingle import SHIFTS
from .city_resale_breadthstability import state
from .city_resale_flatfill import history
from .city_resale_rankcredit import ranks
from .city_resale_votetwin import CLOCK
from .city_resale_yearmean import update
from .run_city_early_cross import cold

MODELS = "JTRH"


def phase(paths, regions, province, excess):
    peers = {k: row for k, row in paths.items() if regions[k] != province}
    zero = (0, 0, 0)

    def check(j, offset=zero, omit=None):
        triples = [
            row[3 * j : 3 * j + 3] for k, row in peers.items() if regions[k] != omit
        ]
        return state(triples, 1, offset)[j]

    latest = [row[-3:] for row in peers.values()]
    if 2 * sum(prod(row) > 1000**3 for row in latest) <= len(latest):
        return None
    if not check(1):
        return "annual" if excess else None
    if not check(0):
        return None
    for j in (0, 1):
        if not all(check(j, s) for s in SHIFTS):
            return None
        if not all(check(j, omit=p) for p in {regions[k] for k in peers}):
            return None
    return "wave"


def select(calls, paths, regions, excess):
    phases = {}
    out = {}
    for a, values in calls.items():
        if values.keys() != regions.keys():
            raise ValueError("missing rank panel")
        chosen = out[a] = {}
        for k, q in ranks(values, regions).items():
            if q != 0 or values[k] <= 0 or paths[k][-1] > 1000:
                continue
            p = regions[k]
            if p not in phases:
                phases[p] = phase(paths, regions, p, excess)
            if phases[p]:
                chosen[k] = phases[p]
    return out


def scales(w, old, paths):
    if any(w[k] != old[k] for k in CLOCK) or w["cities"].keys() != old["cities"].keys():
        raise ValueError("different ranking clock or cities")
    calls = {a: {} for a in MODELS}
    for k, c in w["cities"].items():
        prior = old["cities"][k]["forecast_pct"]
        if any(prior[a] != c["forecast_pct"][a] for a in "NL"):
            raise ValueError("changed anchor")
        ticks = paths[k][-3:]
        calls["J"][k] = c["forecast_pct"]["J"]
        calls["T"][k] = prior["T"]
        calls["R"][k] = (prod(ticks) - 10**9) / 10**7
        calls["H"][k] = cold(ticks)
    return calls


def actions(selected, k, positive):
    if not positive:
        return ""
    flags = "P" if k in selected["J"] and k in selected["R"] else ""
    return flags + "".join(
        a for a, m in zip("ABCD", "JTHR", strict=True) if k in selected[m]
    )


def replay(g, twin, cal, lag, regions):
    tape = []
    for i, (w, old) in enumerate(zip(g["windows"], twin["windows"], strict=True)):
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, j) for j in range(-5, 1)]
        selected = {a: {} for a in MODELS}
        calls = {}
        if i >= 19 and all(regions.keys() <= cal[d][1].keys() for d in dates):
            if any(str(cal[d][0]) > w["issued_on"] for d in dates):
                raise ValueError("unpublished price")
            paths = {k: [cal[d][1][k] for d in dates] for k in regions}
            calls = scales(w, old, paths)
            selected = select(
                calls, paths, regions, bool(w["annual"] and w["annual"]["positive"])
            )
        elif i >= 19 and w["complete_panel"]:
            raise ValueError("lost complete panel")
        cells = {}
        for k, c in w["cities"].items():
            if (k in selected["J"]) != ("P" in c["flags"]) or (
                k in selected["J"]
                and (selected["J"][k] == "annual") != ("A" in c["flags"])
            ):
                raise ValueError("different parent selection")
            flags = actions(selected, k, c["forecast_sign"]["J"] > 0)
            candidates = {
                a: [calls[a][k], chosen[k]]
                for a, chosen in selected.items()
                if k in chosen
            }
            cells[k] = {**update(c, flags), "load_rank": candidates}
        tape.append({**w, "cities": cells})
    return tape


def draws(names):
    rng = Random(20261215)
    population = sorted(names)
    return [rng.sample(population, 16) for _ in range(5000)]


def compare(seq, group, model, samples):
    rows = []
    dev = dict.fromkeys(seq[-1]["cities"], Fraction(0))
    for w in seq:
        picked = {k: c for k, c in w["cities"].items() if model in c["load_rank"]}
        if not picked:
            continue
        mean = Fraction(-sum(c["observed_sign"] for c in picked.values()), len(picked))
        for k, c in picked.items():
            x, source = c["load_rank"][model]
            gain = -c["observed_sign"]
            y = c["observed_pct"]
            rows.append((w["origin"], k, gain, abs(y + x / 2) - abs(y - x), source))
            if not w["origin"].startswith("2014-"):
                dev[k] += gain - mean

    def effect(keys):
        return sum(dev[k] for k in keys)

    observed = effect(group)
    return {
        "all": matched(rows, group),
        "outside": matched([r for r in rows if not r[0].startswith("2014-")], group),
        "residual": float(observed),
        "at_or_below": sum(effect(s) <= observed for s in samples),
        "draws": len(samples),
    }


def matched(rows, group):
    def panel(part):
        return {
            "n": len(part),
            "net": sum(r[2] for r in part),
            "error_sum": fsum(r[3] for r in part),
        }

    other = [r for r in rows if r[1] in group]
    main = [r for r in rows if r[1] not in group]
    expected = []
    unmatched = []
    for t in sorted({r[0] for r in other}):
        ref = panel([r for r in main if r[0] == t])
        batch = [r for r in other if r[0] == t]
        if ref["n"]:
            expected.append(len(batch) * ref["net"] / ref["n"])
        else:
            unmatched.extend(batch)
    return {
        "main": panel(main),
        "other": panel(other),
        "unmatched": panel(unmatched),
        "expected": fsum(expected),
        "matched_months": len(expected),
    }
