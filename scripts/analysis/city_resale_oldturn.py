"""Seed settled-history decisions with earlier local-only switches."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band, extra_checks, releases
from .city_resale_era import MAIN, robust
from .city_resale_identity import histories
from .city_resale_netflat import certain
from .city_resale_priced import select, settle, sufficient
from .city_reversal_metrics import paired

__all__ = ("ARMS", "PAIRS", "audit", "early", "extra_checks", "replay")
ARMS = "NBDGPAL"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def availability(new, clock, k, s):
    m = date.fromisoformat(clock["reference_month"] + "-01")
    months = [str(add_months(m, i))[:7] for i in (-2, -1, 0)]
    if not all(q in new for q in months):
        return None
    if any(new[q][0] > clock["issued_on"] for q in months):
        raise ValueError("unpublished early signal")
    return certain([new[q][1][k] for q in months]) == s


def early(panel, clocks, new):
    rows = []
    for i, (before, after) in enumerate(
        zip(panel["initial"]["rows"], panel["revision"]["rows"], strict=True)
    ):
        initial, revision = clocks["initial"][i], clocks["revision"][i]
        t = initial["origin"]
        if t != revision["origin"] or initial["issued_on"] >= revision["issued_on"]:
            raise ValueError("different initial clock")
        old, now = (
            {k: w[k]["forecast_sign"]["N"] for k in MAIN} for w in (before, after)
        )
        events = []
        for k, s in now.items():
            c = after[k]
            if (
                c["origin"] != t
                or before[k]["origin"] != t
                or before[k]["observed_pct"] != c["observed_pct"]
            ):
                raise ValueError("different early labels")
            if s * old[k] != -1 or not robust(
                [s * (v - old[j]) for j, v in now.items() if j != k]
            ):
                continue
            q = availability(new, initial, k, s)
            events.append([k, s, q, -s * c["observed_sign"]])
        rows.append(
            {
                "origin": t,
                "label_ready": revision["label_ready"],
                "target_month": revision["target_month"],
                "events": events,
            }
        )
    if len(rows) != 19:
        raise ValueError("incomplete seed period")
    return rows


def seeds(rows, ids, train, clock):
    records = []
    for i, w in enumerate(rows, -19):
        if w["target_month"] >= clock["reference_month"]:
            continue
        if w["label_ready"] >= clock["issued_on"]:
            raise ValueError("unsettled history")
        items = [
            (ids[k], s, q, g)
            for k, s, q, g in w["events"]
            if q is not None and ids[k] in train
        ]
        if items:
            records.append((i, items))
    return records


def decide(seed, settled, group, q):
    both = seed + settled
    full = select(both, group, None, q)
    base = select(settled, group, None, q)
    main = [r for r in seed if r[0] < -10] + settled
    flags = {
        "B": sufficient(full),
        "D": sufficient(base),
        "P": q,
        "G": True,
        "A": sufficient(select(main, group, None, q)),
        "L": sufficient(select(both, group, None, q, 1)),
    }
    return flags, full, base


def replay(windows, clock, book, ids, train):
    data, (resale, new, history) = book
    if windows is data[2]["current"]:
        history = []
    old = {w["origin"]: w for w in data[1]["initial"]}
    cutoffs = histories([clock[w["origin"]] for w in windows])
    records = []
    rows = []
    cursor = 0
    for (w, info), end in zip(
        releases(windows, clock, (data, resale), ids), cutoffs, strict=True
    ):
        while cursor < end:
            events = settle(rows[cursor], ids, train)
            if events:
                records.append((cursor, events))
            cursor += 1
        t = w["origin"]
        seed = seeds(history, ids, train, clock[t]) if info else []
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            record = None
            if k in info:
                s, prior, _ = info[k]
                m = date.fromisoformat(old[t]["reference_month"] + "-01")
                q = certain(prices(new, m, k, 3, old[t]["issued_on"])) == s
                flags, full, base = decide(seed, records, ids[k], q)
                p.update({a: prior if act else n for a, act in flags.items()})
                record = [s, q, (full, base)]
            cells[k] = {**project(c, p), "record": record}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        for k, c in w["cities"].items():
            r = c.get("record")
            if not r:
                continue
            s, q, (full, base) = r
            tag = "seeded" if full != base else "unchanged"
            for name in ("all", tag, band(c)):
                by[name].append(c)
            if full != base:
                events.append([w["origin"], k, s, q, full, base])
    return {
        "events": events,
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }
