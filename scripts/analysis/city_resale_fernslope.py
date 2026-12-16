"""Estimate the signed correction to prequential risk, not a probability mixture."""

from collections import defaultdict
from math import fsum, prod
from statistics import mean

from .city_resale_bullmix import dedup
from .city_resale_fernpeer import changes, passes, stack
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import accept, outcomes, periods, score, settle
from .city_resale_whmix import month


def slope(data):
    if len(data) < 12:
        return None
    scale = fsum(mean(x * x for x, _ in b) for b in data)
    if not scale:
        return [0.0, 0.0]
    return [fsum(mean(x * y[i] for x, y in b) for b in data) / scale for i in range(2)]


def estimate(p, u, beta):
    if beta is None:
        return None, ""
    values = [
        [base, previous, round(min(1.0, max(0.0, base + b * (u - 0.5))), 12)]
        for (base, _, previous), b in zip(p, beta, strict=True)
    ]
    bad, benefit = values
    flags = ("P" if bad[2] > 0.5 else "") + ("B" if bad[0] > 0.5 else "")
    flags += ("C" if bad[2] > 0.5 else "") + ("D" if benefit[2] > 0.5 else "")
    return values, flags


def adjust(rows, trace, tape, cal):
    pending = defaultdict(list)
    past = {t: (day, cells) for t, day, cells in tape}
    for t, k, p, u in trace:
        pending[t].append((k, p, u))
    train = []
    latest = None
    for r in rows:
        while pending and month(t := next(iter(pending)), 6) < r["month"]:
            issued, cells = past[t]
            ms = periods(t)
            if issued >= r["issued"] or any(str(cal[m][0]) >= r["issued"] for m in ms):
                raise ValueError("unsettled donor score")
            batch = []
            for k, p, u in pending.pop(t):
                y = (prod(cal[m][1][k] for m in ms) - 10**18) / 10**16
                diff = [
                    a - b for a, b in zip(outcomes(cells[k]["R"], y), p, strict=True)
                ]
                batch.append((u - 0.5, diff))
            train.append(batch)
            latest = t
        if latest != r["stack_last"] or len(train) != r["stack_months"]:
            raise ValueError("changed donor clock")
        beta = slope(train)
        p, flags = estimate(r["p"], r["rank"], beta)
        if ("B" in flags) != ("B" in r["actions"]):
            raise ValueError("changed matched comparator")
        r.update(beta=beta, p=p, actions=flags)


def audit(rows):
    data = [r for r in rows if r["beta"] is not None]
    return {
        name: changes(
            [r for r in data if (r["beta"][0] > 0) - (r["beta"][0] < 0) == sign]
        )
        for name, sign in (("positive", 1), ("negative", -1), ("zero", 0))
    }


def replay(panel, old, cal, parent, reference):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            keys = g["groups"][group]
            pool = "market16" if group == "other48" else "other48"
            seq = tape if group == "primary" else tape[19:]
            prior = parent[s][group]
            rows, trace = stack(tape, g, s, g["groups"][pool], keys, cal)
            if trace != prior["donor_predictions"] or any(
                any(a[k] != r[k] for k in r)
                for r, a in zip(rows, prior["ledger"], strict=True)
            ):
                raise ValueError("changed peer forecasts")
            adjust(rows, trace, tape, cal)
            targets = labels(g["windows"], cal)
            settle(rows, targets, cal)
            q = z[group] = score(seq, keys, targets, rows, prior)
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                v = q[tag]
                if any(v["scores"][a] != prior[tag]["scores"][a] for a in "JRB"):
                    raise ValueError("different control")
                v["previous"] = reference[s][group][tag]["scores"]["P"]
                part = [r for r in rows if r["origin"] >= seq[i][0]]
                v["changes"] = changes(part)
                v["signed"] = audit(part)
                v["outside"] = changes(
                    [r for r in part if r["origin"][:7] != "2021-07"]
                )
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            z["checks"][group + "_P"] = passes(q)
            for a in "CD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
