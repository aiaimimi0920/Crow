"""Combine disjoint stall alerts and group overlapping outcomes across both clocks."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def flags(up, current, excess, annual, concentrated):
    broad = dispersed = False
    if up and current:
        n = current["cities"]
        broad = 2 * current["positive"] > n
        x, y = current["raw"]
        dispersed = 2 * x >= n * y
    expanded = broad and excess
    if annual != (expanded and dispersed) or (
        concentrated and (not broad or dispersed)
    ):
        raise ValueError("incompatible breadth phases")
    tests = (
        annual or concentrated,
        annual,
        concentrated,
        expanded,
        expanded or concentrated,
    )
    return "".join(k for k, on in zip("PABCD", tests, strict=True) if on)


def replay(g, wave, cal, lag):
    if g["groups"] != wave["groups"]:
        raise ValueError("different breadth groups")
    tape = []
    for w, old in zip(g["windows"], wave["windows"], strict=True):
        history(cal, w, lag)
        if any(
            old[k] != w[k]
            for k in ("origin", "issued_on", "reference_month", "support")
        ):
            raise ValueError("different breadth clock or support")
        excess = bool(w["annual"] and w["annual"]["positive"])
        cells = {}
        for k, c in w["cities"].items():
            b = old["cities"][k]
            key = b["support_key"]
            current = w["support"][key][1] if key is not None else None
            actions = flags(
                c["forecast_sign"]["J"] == 1,
                current,
                excess,
                "A" in c["flags"],
                "P" in b["flags"],
            )
            result = update(c, actions)
            if result["forecast_pct"]["B"] != b["forecast_pct"]["P"]:
                raise ValueError("different breadth action")
            cells[k] = {**result, "support_key": key}
        tape.append({**w, "cities": cells})
    return tape


def segments(origins):
    intervals = []
    index = {}
    for t in sorted(set(origins)):
        m = date.fromisoformat(t).replace(day=1)
        start, end = (str(add_months(m, j))[:7] for j in (1, 6))
        if not intervals or start > intervals[-1][1]:
            intervals.append([start, end])
        else:
            intervals[-1][1] = end
        index[t] = len(intervals) - 1
    return intervals, index


def audit(seq, members, cal, periods):
    intervals, index = periods
    rows = [Counter() for _ in intervals]
    extra: Counter = Counter()
    for w in seq:
        for k in members:
            c = w["cities"][k]
            actions = c["flags"]
            if not actions:
                continue
            gain = -c["observed_sign"]
            for arm, base in (("C", "A"), ("D", "P")):
                if arm in actions and base not in actions:
                    extra[arm] += gain
                    extra[arm + "_n"] += 1
            if "P" not in actions:
                continue
            t = w["origin"]
            m = date.fromisoformat(t).replace(day=1)
            worst = (
                prod(2 * cal[add_months(m, i)][1][k] + 1 for i in range(1, 7)) - 2000**6
            )
            r = rows[index[t]]
            r.update(n=1, adverse=int(worst < 0) - int(worst > 0))
            for arm in "PAB":
                if arm in actions:
                    r[arm] += gain
    total: Counter = Counter()
    for r in rows:
        total.update(r)
    total["drop_two"] = sum(sorted([0, 0, *[r["P"] for r in rows]])[:-2])
    for arm in "AB":
        total[arm + "_positive"] = sum(r[arm] > 0 for r in rows)
    return {"segments": rows, "total": total, "extra": extra}
