"""Cross-panel calibration using only settled, non-overlapping donor months."""

from collections import defaultdict
from datetime import date
from math import fsum, prod
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_dipcap import interval
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_whmix import month


def state(f, previous, votes, n):
    d = direction(f)
    p = direction(previous)
    if not d or not p:
        return None
    return (
        ("up" if d > 0 else "down")
        + ("_stay" if d == p else "_turn")
        + ("_with" if votes[d] * 2 > n else "_other")
    )


def adjust(f, h):
    if h is None or not direction(f):
        return dict.fromkeys("PBCD", f)
    d = direction(f)
    flip = direction(h) == -d
    b = (f + d * max(0, d * h)) / 2
    out = {
        "P": -f / 2 if flip else f,
        "B": b,
        "C": -f / 2 if flip else b,
        "D": f if direction(h) == d else f / 2,
    }
    if any(direction(v) != (-d if flip and k in "PC" else d) for k, v in out.items()):
        raise ValueError("changed coverage or direction")
    return out


def settle(t, batch, ref, day, cal):
    origin = date.fromisoformat(t).replace(day=1)
    periods = [add_months(origin, i) for i in range(1, 7)]
    if str(periods[-1])[:7] >= ref or any(str(cal[m][0]) >= day for m in periods):
        raise ValueError("unsettled calibration month")
    return {
        tag: median(
            (prod(cal[m][1][k] for m in periods) - 10**18) / 10**16 for k in cities
        )
        for tag, cities in batch.items()
        if len(cities) >= 3
    }


def select(history):
    rows = []
    for t, v in reversed(history):
        if not rows or month(t, 6) <= rows[-1][0][:7]:
            rows.append([t, v])
    return {
        "rows": rows,
        "value": median(v for t, v in rows) if len(rows) >= 3 else None,
    }


def forecast(tape, windows, keys, donors, cal):
    if set(keys).intersection(donors):
        raise ValueError("overlapping donors")
    past = defaultdict(list)
    pending = {}
    old = {}
    book = {}
    results = []
    for (t, day, cells), w in zip(tape, windows, strict=True):
        ref = w["reference_month"]
        if t != w["origin"] or day != w["issued_on"]:
            raise ValueError("unaligned forecast")
        while pending:
            u = next(iter(pending))
            if month(u, 6) >= ref:
                break
            for tag, h in settle(u, pending.pop(u), ref, day, cal).items():
                past[tag].append((u, h))
        available = all(k in cells for k in donors)
        counts = {
            d: sum(direction(cells[k]["R"]) == d for k in donors) if available else 0
            for d in (-1, 1)
        }
        tags = {
            k: state(row["R"], old.get(k, 0), counts, len(donors))
            if available
            else None
            for k, row in cells.items()
        }
        if available:
            batch = pending[t] = defaultdict(list)
            for k in donors:
                if name := tags[k]:
                    batch[name].append(k)
        if keys[0] in cells:
            current = {}
            info = book[t] = {"groups": {}, "cities": {}}
            for k in keys:
                f = cells[k]["R"]
                name = tags[k]
                stats = info["groups"]
                if name and name not in stats:
                    stats[name] = select(past[name])
                h = stats[name]["value"] if name else None
                values = adjust(f, h)
                info["cities"][k] = [name, *values.values()]
                current[k] = {**cells[k], **values, "tag": name, "ready": h is not None}
            results.append((t, current))
        old = {k: v["R"] for k, v in cells.items()}
    return book, results


def summarize(seq, targets):
    cells = [(v, targets[t, k][0]) for t, row in seq for k, v in row.items()]
    n = len(cells)
    scores = {}
    for a in "JRPBCD":
        scores[a] = {
            "hits": sum(direction(v[a]) == direction(y) for v, y in cells),
            "coverage": sum(bool(direction(v[a])) for v, y in cells),
            "mae": fsum(abs(v[a] - y) for v, y in cells) / n,
            "wrong_loss": fsum(
                abs(v[a] - y) for v, y in cells if direction(v["R"]) != direction(y)
            ),
        }

    def effect(v, y):
        return int(direction(v["P"]) == direction(y)) - int(
            direction(v["R"]) == direction(y)
        )

    monthly = [
        sum(effect(v, targets[t, k][0]) for k, v in row.items()) for t, row in seq
    ]
    losses = [
        fsum(
            abs(v["B"] - targets[t, k][0]) - abs(v["R"] - targets[t, k][0])
            for k, v in row.items()
        )
        / len(row)
        for t, row in seq
    ]
    detail = {}
    for age in ("turn", "stay"):
        group = [(v, y) for v, y in cells if v["ready"] and age in v["tag"]]
        changed = [(v, y) for v, y in group if v["P"] != v["R"]]
        detail[age] = [len(group), len(changed), sum(effect(v, y) for v, y in changed)]
    return {
        "n": n,
        "scores": scores,
        "age": detail,
        "band": interval(losses),
        "drop_six": sum(monthly)
        - max(sum(monthly[i : i + 6]) for i in range(len(seq) - 5)),
    }


def passes(q, a):
    for tag in ("all", "recent"):
        v = q[tag]
        scores = v["scores"]
        r = scores["R"]
        x = scores[a]
        if a in "PC":
            if v["drop_six"] <= 0 or any(
                x["hits"] <= base["hits"]
                or x["coverage"] < base["coverage"]
                or x["mae"] > base["mae"]
                for base in (r, scores["J"], v["previous"])
            ):
                return False
        elif (
            x["mae"] >= r["mae"]
            or x["wrong_loss"] > r["wrong_loss"]
            or x["hits"] != r["hits"]
            or x["coverage"] != r["coverage"]
        ):
            return False
    return True


def replay(panel, old, cal, parent):
    out = {}
    for stage, g in panel.items():
        tape = calls(g, old[stage], stage, cal)
        z = out[stage] = {"checks": {"independent": False}}
        for group in GROUPS:
            pool = "market16" if group == "other48" else "other48"
            keys = g["groups"][group]
            book, seq = forecast(tape, g["windows"], keys, g["groups"][pool], cal)
            targets = labels(g["windows"], cal)
            q = z[group] = {"book": book, "donors": pool}
            for name, batch in (
                ("all", seq),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                v = q[name] = summarize(batch, targets)
                prior = parent[stage][group][name]
                v["previous"] = prior["previous"]
                for a in "JR":
                    if any(
                        v["scores"][a][k] != x for k, x in prior["scores"][a].items()
                    ):
                        raise ValueError("changed reference")
            for a in "PBCD":
                z["checks"][group + "_" + a] = passes(q, a)
    return out
