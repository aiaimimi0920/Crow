"""Bound the effect of incomplete training inputs without selecting a scenario."""

from collections import defaultdict
from copy import deepcopy
from datetime import date

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band, extra_checks, releases
from .city_resale_identity import histories
from .city_resale_netflat import certain
from .city_resale_oldturn import availability, seeds
from .city_resale_priced import select, settle, sufficient
from .city_reversal_metrics import paired

__all__ = ("ARMS", "PAIRS", "audit", "extra_checks", "replay", "scenarios")
UNKNOWN = ("无锡", "秦皇岛", "济宁")
FILLED = {("2012-04-12", "无锡"), ("2012-06-12", "北京")}
CASES = tuple(f"S{i:03b}" for i in range(8))
ARMS = ("N", "B", "D", "G", *CASES)
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + ("B-D", "B-G")


def scenarios(original, initial, new):
    rows = deepcopy(original)
    missing = {}
    for w in rows:
        for e in w["events"]:
            if e[2] is None:
                key = (w["origin"], e[0])
                if key in missing:
                    raise ValueError("duplicate training gap")
                missing[key] = e
    if missing.keys() != FILLED | {("2011-10-12", k) for k in UNKNOWN}:
        raise ValueError("different gaps")
    for t, k in FILLED:
        e = missing[t, k]
        e[2] = availability(new, initial[t], k, e[1])
        if e[2] is None:
            raise ValueError("missing supplement")
    out = {"B": rows, "D": original}
    for arm in CASES:
        case = deepcopy(rows)
        assignments = dict(zip(UNKNOWN, arm[1:], strict=True))
        for w in case:
            for e in w["events"]:
                if e[2] is None:
                    e[2] = assignments[e[0]] == "1"
        out[arm] = case
    return out


def decide(seeded, records, group, q):
    detail = {
        a: select(history + records, group, None, q) for a, history in seeded.items()
    }
    return detail, [a for a, sample in detail.items() if sufficient(sample)]


def replay(windows, clock, book, ids, train):
    data, (resale, new, cases) = book
    simple = windows is data[2]["current"]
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
        seeded = {
            a: seeds(history, ids, train, clock[t]) if info and not simple else []
            for a, history in cases.items()
        }
        cells = {}
        for k, c in w["cities"].items():
            p = dict.fromkeys(ARMS, c["forecast_pct"]["N"])
            record = None
            if k in info:
                s, prior, _ = info[k]
                m = date.fromisoformat(old[t]["reference_month"] + "-01")
                q = certain(prices(new, m, k, 3, old[t]["issued_on"])) == s
                detail, held = decide(seeded, records, ids[k], q)
                p.update(dict.fromkeys(["G", *held], prior))
                record = [s, q, (detail, held)]
            cells[k] = {**project(c, p), "record": record}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        for k, c in w["cities"].items():
            if not c.get("record"):
                continue
            s, q, (detail, held) = c["record"]
            for name in ("all", band(c)):
                by[name].append(c)
            if any(v != detail["B"] for v in detail.values()):
                events.append([w["origin"], k, s, q, detail, held])
                if detail["B"] != detail["D"]:
                    by["recovered"].append(c)
                if any((a in held) != ("B" in held) for a in CASES):
                    by["uncertain"].append(c)
    return {
        "events": events,
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }
