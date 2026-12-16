"""Apply two signed policies to one common pre-intervention forecast."""

from math import fsum, isclose

from .city_direction import direction
from .city_resale_landentry import GROUPS, labels
from .city_resale_sectorrate import mask, rates
from .city_resale_sectorwatch import KNOWN, signal
from .city_resale_streakjoint import calls, compare
from .city_resale_synthfold import plan, windows
from .city_resale_synthrate import capped

BASES = ("J", "cap", "fold", "rate")


def combine(cap, up, down):
    if up is not None:
        if down or direction(cap) != -1 or direction(up) != 1:
            raise ValueError("invalid upward override")
        return up
    if down:
        if direction(cap) != 1 or direction(-cap / 2) != -1:
            raise ValueError("invalid downward override")
        return -cap / 2
    return cap


def draft(stage, g, old, cal, book, loans, span, mirror):
    tape = calls(g, old, stage, cal)
    caps = capped(tape, g["groups"], span, mirror)
    votes = plan(windows(tape, cal, stage), g["groups"]["other48"], caps, stage)
    up = {(r["origin"], r["city"]): r["value"] for r in votes if "P" in r["actions"]}
    periods = {}
    for t, d, cells in tape:
        info = rates(loans, t, d)
        if "C" in mask(False, info):
            q = info["quarters"][-1]
            periods.setdefault(q, []).append(t)
        triggers = {}
        for clock in ("paired", "strict"):
            flags = signal(t, d, book, clock)
            triggers[clock] = bool(flags and "P" in mask("P" in flags["actions"], info))
        for k, v in cells.items():
            cap = caps[t, k]
            value = up.pop((t, k), None)
            down = triggers["paired"] and cap > 0
            v.update(
                cap=cap,
                fold=combine(cap, value, False),
                rate=combine(cap, None, down),
                joint=combine(cap, value, down),
                strict=combine(cap, value, triggers["strict"] and cap > 0),
            )
    if up:
        raise ValueError("unmatched vote")
    return tape, periods


def scores(batch, truth, keys):
    cases = [(v[k], truth[t, k]) for t, _, v in batch for k in keys]
    result = {}
    for a in (*BASES, "joint", "strict"):
        result[a] = {
            "hits": sum(direction(v[a]) == direction(y) for v, y in cases),
            "coverage": sum(bool(direction(v[a])) for v, _ in cases),
            "mae": fsum(abs(v[a] - y) for v, y in cases) / len(cases),
        }
    return {"n": len(cases), "scores": result}


def verify(q, original):
    for a, arm in (("J", "J"), ("cap", "cap"), ("fold", "fold"), ("rate", "P")):
        z = q["scores"][a]
        prior = original["scores"][arm]
        if (
            original["n"] != q["n"]
            or any(z[k] != prior[k] for k in ("hits", "coverage"))
            or not isclose(z["mae"], prior["mae"], abs_tol=1e-12, rel_tol=0)
        ):
            raise ValueError("changed input scores")


def contrast(tape, truth, keys, parent, votes, periods):
    q = {}
    for tag, batch in (
        ("all", tape),
        ("recent", tape[-70:]),
        ("late", tape[-52:]),
        ("other", tape),
        ("excluding_known", [r for r in tape if r[0][:7] not in KNOWN]),
    ):
        cities = [k for k in keys if tag != "other" or k != "北京"]
        q[tag] = scores(batch, truth, cities)
        if tag != "excluding_known":
            verify(q[tag], parent[tag])
    ledger = []
    for t, d, cells in tape:
        for k in keys:
            v = cells[k]
            if v["joint"] != v["cap"]:
                ledger.append(
                    {
                        "city": k,
                        "origin": t,
                        "issued": d,
                        "cap": v["cap"],
                        "value": v["joint"],
                        "arm": "fold" if v["cap"] < 0 else "rate",
                    }
                )
    for arm, ref in (("fold", votes), ("rate", parent)):
        if sorted(
            (r["origin"], r["issued"], r["city"], r["cap"], r["value"])
            for r in ledger
            if r["arm"] == arm
        ) != sorted(
            (r["origin"], r["issued"], r["city"], r["cap"], r["value"])
            for r in ref["ledger"]
            if "P" in r["actions"]
        ):
            raise ValueError("changed policy actions")
    q["ledger"] = ledger
    q["delay"] = {}
    data = {t: cells for t, _, cells in tape}
    for quarter, ts in periods.items():
        if len(ts) < 2 or ts[1] not in data:
            continue
        t = ts[1]
        moves = [-direction(truth[t, k]) for k in keys if data[t][k]["cap"] > 0]
        q["delay"][quarter] = [t, len(moves), sum(moves)]
    return q


def replay(panel, old, cal, prior, book, loans, span, mirror, fold):
    drafts = {
        s: draft(s, g, old[s], cal, book, loans, span[s], mirror[s])
        for s, g in panel.items()
    }
    dates = [
        [(t, sorted(cells)) for t, _, cells in tape] for tape, _ in drafts.values()
    ]
    targets = [
        {j: v[0] for j, v in labels(g["windows"], cal).items()} for g in panel.values()
    ]
    if dates[0] != dates[1] or targets[0] != targets[1]:
        raise ValueError("different target population")
    truth = targets[0]
    results = {s: {"checks": {"independent": False}} for s in panel}
    for a in GROUPS:
        keys = panel["initial"]["groups"][a]
        if keys != panel["revision"]["groups"][a]:
            raise ValueError("different group")
        series = {
            s: tape[0 if a == "primary" else 19 :] for s, (tape, _) in drafts.items()
        }
        checks = {k: compare(series, truth, keys, "joint", k) for k in BASES}
        for s, z in results.items():
            q = z[a] = contrast(
                series[s], truth, keys, prior[s]["paired"][a], fold[s][a], drafts[s][1]
            )
            q["paired"] = checks
            v = q["excluding_known"]["scores"]
            z["checks"][a] = all(
                checks[k]["stable"]
                and checks[k][s]["drop_24"] > 0
                and v["joint"]["hits"] > v[k]["hits"]
                for k in BASES
            )
    return results
