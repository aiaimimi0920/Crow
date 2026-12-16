"""Audit how many independent release months actually support a veto."""

from collections import defaultdict
from statistics import mean

from . import city_resale_flowveto as prior
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_identity import histories
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def learn(history, cells, ids, train):
    groups = defaultdict(list)
    for k, c in cells.items():
        ballot = c["ballot"]
        if ballot not in ("old", "mixed") or ids[k] not in train:
            continue
        tag = c["source"] + "/" + ballot
        for group in history:
            if group != ids[k]:
                groups[group, tag].append(c)
                groups[group, "pool"].append(c)
    for (group, tag), cs in groups.items():
        delta = paired(cs, "C", "D")
        history[group][tag].append((delta["net"] / len(cs), delta["mae_delta_pp"]))


def support(values):
    return [
        len(values),
        len(values) >= 3
        and mean(v for v, _ in values) > 0
        and mean(e for _, e in values) <= 0,
    ]


def apply(c, history):
    f = c["forecast_pct"]
    p = dict.fromkeys(ARMS, f["D"])
    p.update(N=f["N"], A=f["B"], P=f["P"], C=f["C"], Y=f["Y"])
    ballot = c["ballot"]
    trace = None
    if ballot and ballot != "missing":
        p["H"] = f["P"]
        if ballot != "new":
            tag = c["source"] + "/" + ballot
            n, ok = support(history[tag])
            total, pooled = support(history["pool"])
            trace = [tag, n, ok, total, pooled]
            if ok:
                p["B"] = f["C"]
            if pooled:
                p["R"] = f["C"]
    return {**project(c, p), "support": trace}


def replay(windows, clock, book, ids, train):
    rows = prior.replay(windows, clock, book, ids, train)
    history = {group: defaultdict(list) for group in set(ids.values())}
    schedule = [clock[w["origin"]] for w in rows]
    start = 0
    out = []
    for w, end in zip(rows, histories(schedule), strict=True):
        while start < end:
            learn(history, rows[start]["cities"], ids, train)
            start += 1
        cells = {k: apply(c, history[ids[k]]) for k, c in w["cities"].items()}
        out.append({"origin": w["origin"], "cities": cells})
    return out


def veto(rows):
    by = defaultdict(list)
    clusters = defaultdict(list)
    log = []
    traces = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        groups = defaultdict(list)
        for k, c in w["cities"].items():
            if not c["ballot"]:
                continue
            tag = c["source"] + "/" + c["ballot"]
            groups[tag].append(c)
            if c["support"]:
                traces.append([t, k, *c["support"]])
            if c["ballot"] == "new":
                clusters[t].append(c)
                for name, take in (
                    ("all", True),
                    ("other_month", t[:7] != "2021-07"),
                    ("other_year", t[:4] != "2021"),
                    ("recent", t[:4] >= "2022"),
                    (c["source"], True),
                ):
                    if take:
                        by[name].append(c)
        for key, cs in sorted(groups.items()):
            log.append([t, key, paired(cs, "P", "N"), paired(cs, "C", "N")])
    rates = [paired(cs, "C", "H")["net"] / len(cs) for cs in clusters.values()]
    return {
        "monthly": log,
        "training": traces,
        "months": len(rates),
        "equal_month": mean(rates) if rates else None,
        "veto": {tag: paired(cs, "C", "H") for tag, cs in by.items()},
    }


def audit(rows):
    return {**yearly.audit(rows), **veto(rows)}


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        if not a["audit"]["monthly"]:
            continue
        for arm in "AC":
            delta = a["pairs"]["B-" + arm]
            checks[name + "_vs_" + arm] = (
                delta["net"] > 0 and delta["mae_delta_pp"] <= 0
            )
        if a["scores"]["C"]["hits"] - a["scores"]["H"]["hits"] != a["audit"][
            "veto"
        ].get("all", {}).get("net", 0):
            raise ValueError("unreconciled vetoes")
    return {}
