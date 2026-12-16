"""Isolate new price information from changes in fitted risk and candidate direction."""

from collections import defaultdict, deque
from datetime import date
from math import tanh

import numpy as np

from src.analysis.six_month.contracts import add_months

from . import city_resale_pairrisk as risk
from . import city_resale_riskgap as gap
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices

ARMS = gap.ARMS
PAIRS = gap.PAIRS


def observe(cal, peers, info, keys):
    m = date.fromisoformat(info["reference_month"] + "-01")
    at = info["issued_on"]
    broad = risk.market_at(peers, m, at)
    local = {k: prices(cal, m, k, 1, at)[0] for k in keys}
    return local, broad[:2]


def row(d, price, market):
    s = direction(d)
    return [
        1,
        s,
        tanh(abs(d)),
        tanh(s * (price - 1000) / 5),
        s * market[0],
        s * market[1],
    ]


def coefficients(seq, old, ids, train, cal, peers):
    pools = risk.membership(ids, train)
    fit = {g: (6 * np.diag([0.0] + [1.0] * 5), np.zeros(6)) for g in pools}
    waiting = deque()
    out = {}
    for info in seq:
        t = info["origin"]
        m = date.fromisoformat(info["reference_month"] + "-01")
        if add_months(m, -5) < min(cal):
            continue
        while waiting and risk.mature(cal, waiting[0][0], m, info["issued_on"]):
            first, xs = waiting.popleft()
            target = {
                k: risk.targets(
                    prices(cal, add_months(first, 8), k, 7), x[1], "initial"
                )[0]
                for k, x in xs.items()
            }
            for g, pool in pools.items():
                keys = [k for k in xs if k in pool]
                if not keys:
                    continue
                x = np.array([xs[k] for k in keys])
                y = np.array([target[k] for k in keys])
                xx, xy = fit[g]
                xx += x.T @ x / len(keys)
                xy += x.T @ y / len(keys)
        prices0, market = observe(cal, peers, info, ids)
        xs = {}
        for k, c in old[t].items():
            d = c["forecast_pct"]["N"]
            if direction(d) and ids[k] in train:
                xs[k] = row(d, prices0[k], market)
        waiting.append((m, xs))
        out[t] = (
            prices0,
            market,
            {
                g: np.linalg.solve(xx, xy)
                for g, (xx, xy) in fit.items()
                if xx[0, 0] >= 36
            },
        )
    return out


def delta(beta, old, new, earlier, current):
    before = row(old[0], *earlier)
    p = round(float(np.clip(before @ beta, 0, 1)), 9)
    if p != old[1]["H"][0]:
        raise ValueError("initial risk mismatch")
    change = (np.array(row(new, *current)) - np.array(row(new, *earlier))) * beta
    return tuple(
        round(float(v), 9) > 0 for v in (sum(change), change[3], sum(change[4:]))
    )


def choose(f, prior, flags, selected, local_gate):
    p = dict.fromkeys(ARMS, f["D"])
    p["N"] = f["N"]
    total, local, peer = flags
    tests = {
        "B": selected and total,
        "A": selected,
        "C": total,
        "Y": selected and local,
        "P": selected and peer,
        "H": selected and peer and local,
        "R": local_gate,
    }
    p.update({k: prior for k, v in tests.items() if v})
    return p


def replay(windows, clock, book, ids, train):
    data, ((cal, _), peers) = book
    stage, seq, panels = data
    rows = gap.replay(windows, clock, book, ids, train)
    if stage == "initial":
        return rows
    old = panels["simple" if windows is panels["current"] else "joint"]
    table = {w["origin"]: w["cities"] for w in old}
    frozen = coefficients(seq["initial"], table, ids, train, cal, peers)
    initial = gap.earlier(windows, clock, book, ids, train)
    for w in rows:
        t = w["origin"]
        if not initial[t]:
            continue
        a, b, models = frozen[t]
        c, d = observe(cal, peers, clock[t], ids)
        for k, cell in w["cities"].items():
            if not cell["risk_gap"]:
                continue
            f = cell["forecast_pct"]
            source = initial[t][k]
            flags = delta(models[ids[k]], source, f["D"], (a[k], b), (c[k], d))
            selected = cell["risk_gap"] == "11"
            p = choose(f, source[0], flags, selected, f["R"] != f["D"])
            cell.update(
                project(cell, p),
                components=(selected, *flags),
                risk_gap="11" if selected and flags[0] else "00",
            )
    return rows


def audit(rows):
    groups = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            if not c.get("components"):
                continue
            selected, total, local, peer = c["components"]
            tag = "".join(str(int(v)) for v in (total, local, peer))
            gain = -c["observed_sign"] * c["forecast_sign"]["D"]
            groups["all_" + tag].append(gain)
            if selected:
                groups["selected_" + tag].append(gain)
    return {
        **gap.audit(rows),
        "components": {k: [len(v), sum(v)] for k, v in groups.items()},
    }


def extra_checks(stats, transfer, checks):
    gap.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        checks[name + "_vs_score"] = g["all"]["pairs"]["B-A"]["net"] > 0
    return {}
