"""Learn whether to hold a switch using only earlier settled outcomes in other groups."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band, extra_checks, releases
from .city_resale_identity import histories
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

__all__ = ("ARMS", "PAIRS", "audit", "extra_checks", "replay")
ARMS = "NBDPACFLH"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def select(records, target, side, support, gap=6):
    out = []
    for i, events in reversed(records):
        if out and out[-1][0] - i < gap:
            continue
        scores = [
            gain
            for g, s, q, gain in events
            if g != target
            and (side is None or s == side)
            and (support is None or q == support)
        ]
        if scores:
            out.append((i, sum(scores), len(scores)))
            if len(out) == 6:
                break
    return out


def sufficient(history):
    values = [Fraction(total, n) for _, total, n in history]
    return len(values) >= 3 and sum(values) > max(0, max(values))


def decide(history, group, s, q):
    main = select(history, group, None, q)
    b = sufficient(main)
    return {
        "B": b,
        "D": True,
        "P": q,
        "A": sufficient(select(history, group, None, q, 1)),
        "C": sufficient(select(history, group, s, None)),
        "F": sufficient(select(history, group, None, None)),
        "L": sufficient(select(history, group, s, q)),
        "H": b or len(main) < 3,
    }, main


def settle(row, ids, train):
    events = []
    for k, c in row["cities"].items():
        if ids[k] in train and c["record"] is not None:
            s, q, _ = c["record"]
            events.append((ids[k], s, q, -s * c["observed_sign"]))
    return events


def replay(windows, clock, book, ids, train):
    data, (resale, new) = book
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
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            record = None
            if k in info:
                s, prior, _ = info[k]
                m = date.fromisoformat(old[t]["reference_month"] + "-01")
                v = prices(new, m, k, 3, old[t]["issued_on"])
                q = certain(v) == s
                flags, selected = decide(records, ids[k], s, q)
                p.update({a: prior if act else n for a, act in flags.items()})
                record = [
                    s,
                    q,
                    [[rows[i]["origin"], gain, count] for i, gain, count in selected],
                ]
            cells[k] = {**project(c, p), "record": record}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        for k, c in w["cities"].items():
            detail = c.get("record")
            if not detail:
                continue
            s, q, training = detail
            made = c["forecast_sign"]["B"] != s
            state = "hold" if made else "sparse" if len(training) < 3 else "unstable"
            tag = "aligned" if q else "other"
            for name in ("all", tag, state, tag + "_" + state, band(c)):
                by[name].append(c)
            events.append([w["origin"], k, *detail])
    return {
        "events": events,
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }
