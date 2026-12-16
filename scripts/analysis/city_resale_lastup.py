"""Separate early unanimous declines from an individual city's remaining uptrend."""

from collections import defaultdict
from datetime import date

from . import city_resale_rolloff as trend
from .city_diffusion_source import GROUPS as FIRST
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_region_source import GROUPS as SECOND
from .city_resale_ceiling import band
from .city_resale_duel import vector
from .city_resale_netflat import certain
from .city_resale_rebase import COHORTS
from .city_reversal_metrics import paired

ARMS = "NBDALRFC"
PAIRS = (
    tuple(a + "-N" for a in ARMS[1:])
    + tuple("B-" + a for a in ARMS[2:])
    + tuple(a + "-D" for a in ARMS[3:])
)


def units(ids):
    names = COHORTS if len(ids) == 52 else {"0": FIRST, "1": SECOND}
    groups = [(g, keys) for g, panels in names.items() for keys in panels.values()]
    if (
        any(len(keys) != 4 for _, keys in groups)
        or len(groups) * 4 != len(ids)
        or {k: g for g, keys in groups for k in keys} != ids
    ):
        raise ValueError("unmatched fixed city groups")
    return groups


def highest(v):
    best = max(v.values())
    tied = [k for k, z in v.items() if best - z <= 1e-8]
    return tied[0] if len(tied) == 1 else None


def actions(prior, scores, strong, history):
    if len(history) != 6 or any(direction(v) != -1 for v in prior.values()):
        raise ValueError("not a complete unanimous window")
    lead = highest(scores)
    shallow = highest(prior)
    recent = any(history)
    b = lead if recent and lead in strong else None
    return {
        "B": b,
        "A": lead if lead in strong else None,
        "L": lead if recent else None,
        "R": shallow if recent and shallow in strong else None,
        "F": b if history[-1] else None,
        "C": next(iter(strong)) if recent and len(strong) == 1 else None,
    }


def signals(pair, w, d, beta):
    scores = {}
    strong = set()
    m = date.fromisoformat(w["reference_month"] + "-01")
    for k, v in d.items():
        scores[k] = float(vector(pair, w, k, v) @ beta)
        seq = prices(pair[0], m, k, 6, w["issued_on"])
        if all(certain(seq[-n:]) == 1 for n in (1, 3, 6)):
            strong.add(k)
    return scores, strong


def replay(windows, clock, book, ids, train):
    data, (pair, history) = book
    receipt = history[data[0]]
    panel = (
        receipt["transfer"]["market16" if len(ids) == 16 else "market52"]
        if windows is data[2]["current"]
        else receipt["results"]["joint"]
    )
    fits = panel["all"]["audit"]["fits"]
    baseline = trend.replay(windows, clock, (data, pair), ids, train)
    groups = units(ids)
    tape = defaultdict(list)
    out = []
    for w, z in zip(windows, baseline, strict=True):
        t = w["origin"]
        cells = {}
        for g, keys in groups:
            prior = {k: z["cities"][k]["forecast_pct"]["B"] for k in keys}
            beta = fits[t][g if g in train else "validation"]["B"][2]
            past = tape[keys][-6:]
            picks = {}
            record = None
            if (
                len(past) == 6
                and beta is not None
                and all(direction(v) == -1 for v in prior.values())
            ):
                scores, strong = signals(pair, clock[t], prior, beta)
                picks = actions(prior, scores, strong, past)
                record = [list(keys), past, highest(scores), sorted(strong), picks]
            tape[keys].append(any(direction(v) == 1 for v in prior.values()))
            for k, d in prior.items():
                c = w["cities"][k]
                p = dict.fromkeys(ARMS, d)
                p["N"] = c["forecast_pct"]["N"]
                p.update({a: -d / 2 for a, j in picks.items() if j == k})
                cells[k] = {**project(c, p), "unit": record if k == keys[0] else None}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    events = []
    prior = {}
    monthly = defaultdict(int)
    expected = 0
    independent = []
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for label in trend.periods(t):
            by[label].extend(cs.values())
        if not "2021-02" <= t[:7] <= "2022-12":
            by["outside_cluster"].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            if k != "北京":
                by["outside_beijing"].append(c)
            if not c["unit"]:
                continue
            keys, past, lead, strong, picks = c["unit"]
            events.append([t, keys, past, lead, strong, picks])
            chosen = picks["B"]
            if chosen is None:
                continue
            expected += sum(cs[j]["observed_sign"] for j in keys) / 4
            gain = cs[chosen]["observed_sign"]
            monthly[t] += gain
            if k not in prior or i - prior[k] >= 6:
                independent.append([t, chosen, gain])
                prior[k] = i
    return {
        "events": events,
        "spaced": independent,
        "monthly": dict(monthly),
        "expected": expected,
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        for period in ("all", "recent"):
            section = g[period]
            z = section["audit"]
            if section["pairs"]["B-D"]["net"] != sum(z["monthly"].values()):
                raise ValueError("unreconciled unit total")
            outside = z["slices"]["outside_cluster"]
            checks[name + "_" + period + "_outside_cluster"] = (
                outside["B"]["net"] > outside["D"]["net"]
            )
    return {}
