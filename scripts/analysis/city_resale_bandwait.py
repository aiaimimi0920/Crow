"""First confirmation by both remaining bands; no look-ahead to the third month."""

from collections import Counter
from datetime import date
from itertools import combinations

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction_metrics import error
from .city_resale_bandrelay import leader
from .city_resale_flatfill import history
from .city_resale_yearmean import update


def first(rows, side):
    b = leader(rows[0], side)
    if b is None:
        return None
    values = [1, 1, 1]
    for age, ticks in enumerate(rows[1:], 1):
        if None in ticks:
            return None
        values = [v * x for v, x in zip(values, ticks, strict=True)]
        margins = [side * (v - 1000**age) for v in values]
        if all(z > 0 for i, z in enumerate(margins) if i != b):
            if age != len(rows) - 1:
                return None
            return {"age": age, "side": side, "band": b, "retreat": margins[b] < 0}
    return None


def choose(rows, signs):
    if len(rows) != len(signs) or not 1 <= len(rows) <= 4:
        raise ValueError("unmatched confirmation history")
    latest = None
    for i in range(len(rows) - 2, -1, -1):
        event = first(rows[i:], -signs[i])
        if not event:
            continue
        if latest is None:
            latest = event
        if signs[-1] == -event["side"]:
            return latest, event
    return latest, None


def flags(event):
    if not event:
        return ""
    age = event["age"]
    return ("AB" if event["retreat"] else "PA") + {1: "C", 2: "", 3: "D"}[age]


def replay(g, cal, lag, bands):
    tape: list[dict] = []
    months: list[date] = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        if months and m != add_months(months[-1], 1):
            raise ValueError("nonconsecutive price calendar")
        months.append(m)
        start = max(19, i - 3)
        visible = months[start:]
        if any(str(cal[d][0]) > w["issued_on"] for d in visible):
            raise ValueError("unpublished confirmation")
        cells = {}
        for k, c in w["cities"].items():
            latest = action = None
            if visible:
                latest, action = choose(
                    [bands[d][k] for d in visible],
                    [v["cities"][k]["forecast_sign"]["J"] for v in tape[start:]]
                    + [c["forecast_sign"]["J"]],
                )
            cells[k] = {**update(c, flags(action)), "latest": latest, "action": action}
        tape.append({**w, "cities": cells, "plans": {"months": len(visible)}})
    return tape


def timing(seq, members):
    """Only for evaluation. Count how the label and J moved while waiting."""
    groups: dict[str, Counter] = {
        tag: Counter() for tag in ("absorbed", "flat", "open")
    }
    for i, w in enumerate(seq):
        for k in members:
            c = w["cities"][k]
            e = c["latest"]
            if e is None:
                continue
            h = e["side"]
            old = seq[i - e["age"]]["cities"][k]
            tag = {1: "absorbed", 0: "flat", -1: "open"}[h * c["forecast_sign"]["J"]]
            groups[tag].update(
                n=1,
                old_net=h * old["observed_sign"],
                new_net=h * c["observed_sign"],
                changed=int(c["observed_sign"] != old["observed_sign"]),
                displaced=int(bool(c["action"]) and e != c["action"]),
            )
    return groups


def bucket(e):
    return 4 * (e["age"] - 1) + 2 * int(e["retreat"]) + int(e["side"] > 0)


def ceiling(years):
    total = sum(years.values(), np.zeros(12, dtype=int))
    net, a, b = min(
        (int((total - years[x] - years[y]).clip(min=0).sum()), x, y)
        for x, y in combinations(years, 2)
    )
    return {
        "best": int(total.clip(min=0).sum()),
        "after_two_years": net,
        "omitted": [a, b],
    }


def table(seq, members):
    by_year = {w["origin"][:4]: np.zeros(12, dtype=int) for w in seq}
    hits = np.zeros((2, 12), dtype=int)
    loss = np.zeros((2, 12))
    count = np.zeros(12, dtype=int)
    for i, w in enumerate(seq):
        for k in members:
            c = w["cities"][k]
            if not (e := c["action"]):
                continue
            j = bucket(e)
            count[j] += 1
            gain = e["side"] * c["observed_sign"]
            by_year[w["origin"][:4]][j] += gain
            periods = 2 if i >= len(seq) - 70 else 1
            hits[:periods, j] += gain
            loss[:periods, j] += error(c, "A") - error(c, "J")
    return {
        **ceiling(by_year),
        "n": count.tolist(),
        "hits": hits.tolist(),
        "absolute_error_delta": loss.tolist(),
    }


def joint(tables):
    masks = (np.arange(4096)[:, None] >> np.arange(12)) & 1
    ok = np.ones((4096, 3), dtype=bool)
    for t in tables:
        delta = masks @ np.transpose(t["hits"])
        ok[:, 0] &= delta[:, 0] > 0
        ok[:, 1] &= delta[:, 1] >= 0
        ok[:, 2] &= (masks @ np.transpose(t["absolute_error_delta"]) <= 0).all(axis=1)
    return np.logical_and.accumulate(ok, axis=1).sum(axis=0).tolist()
