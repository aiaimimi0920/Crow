"""City turnover breadth as a second, non-price condition on frozen warnings."""

from collections import defaultdict
from datetime import date
from statistics import median

from src.analysis.six_month.contracts import add_months

from . import city_resale_origintrace as trace
from .city_resale_monthly import select
from .city_resale_votetwin import CLOCK


def votes(data):
    if len(data) < 5:
        return {}
    out = {}
    for k, (mom, yoy) in data.items():
        peers = [v for j, v in data.items() if k != j]
        a = median(r[0] for r in peers)
        b = median(r[1] for r in peers)
        out[k] = int(mom > a and yoy > max(0, b)) - int(mom < a and yoy < min(0, b))
    return out


def edition(t, weekly, monthly):
    w = weekly.get(t[:7])
    m = select(monthly, t, t, 2)
    if w and m:
        raise ValueError("overlapping source calendars")
    if w:
        if w["visible"] >= t:
            raise ValueError("late weekly table")
        data = {
            k: (mom, yoy)
            for k, (_, _, daily, mom, yoy) in w["rows"].items()
            if daily and daily > 0 and None not in (mom, yoy)
        }
        return "weekly", w["id"], votes(data)
    if m:
        key = str(add_months(date.fromisoformat(t).replace(day=1), -2))[:7]
        return "monthly", key, votes({k: (v["mom"], v["yoy"]) for k, v in m.items()})
    return None, None, {}


def actions(row, vote, h):
    if not h:
        raise ValueError("undirected local score")
    opposed = vote == -h
    warning = row[-1] >= 1 / 3
    return (
        ("P" if opposed and warning else "")
        + ("B" if opposed else "")
        + ("C" if warning else "")
        + ("D" if opposed and row[-1] > row[1] else "")
    )


def replay(g, local, weekly, monthly):
    tape = []
    for w, ref in zip(g["windows"], local, strict=True):
        t = w["origin"]
        if t != ref["origin"] or t[8:] != "12" or t > w["issued_on"]:
            raise ValueError("different volume cutoff")
        kind, key, ballot = edition(t, weekly, monthly)
        cells = {}
        matched = {}
        for k, c in w["cities"].items():
            info = None
            if k in ballot and k in ref["rows"]:
                flags = actions(ref["rows"][k], ballot[k], c["forecast_sign"]["A"])
                matched[k] = flags
                if flags:
                    info = {"actions": flags}
            cells[k] = trace.apply(c, info)
        tape.append(
            {
                **{a: w[a] for a in CLOCK},
                "cities": cells,
                "table": {
                    "kind": kind,
                    "key": key,
                    "votes": ballot,
                    "matched": matched,
                },
            }
        )
    return tape


def audit(tape, keys, kind):
    strata = defaultdict(list)
    rows = []
    for w in tape:
        table = w["table"]
        if table["kind"] != kind:
            continue
        for k, flags in table["matched"].items():
            if k not in keys:
                continue
            c = w["cities"][k]
            h = c["forecast_sign"]["A"]
            net = -h * c["observed_sign"]
            rows.append((net, flags))
            if "C" in flags:
                strata[table["key"], h].append((net, "P" in flags))
    expected = 0.0
    best = 0
    for group in strata.values():
        n = sum(p for _, p in group)
        values = sorted((x for x, _ in group), reverse=True)
        expected += n * sum(values) / len(values)
        best += sum(values[:n])
    return {
        "n": len(rows),
        "errors": sum(y == 1 for y, _ in rows),
        "opportunities": sum(y == 1 and "B" in a for y, a in rows),
        "arms": {
            a: {
                "n": sum(a in flags for _, flags in rows),
                "net": sum(y for y, flags in rows if a in flags),
            }
            for a in "PBCD"
        },
        "expected": expected,
        "best": best,
    }
