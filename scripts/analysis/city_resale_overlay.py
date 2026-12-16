"""Replay the price, peer and funding overlays downstream of the peer transition."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from math import prod

from src.analysis.six_month.contracts import add_months

from . import run_city_dual_brake as brake
from . import run_city_funds_downside as downside
from . import run_city_funds_momentum as momentum
from . import run_city_inventory_brake as inventory
from . import run_city_inventory_cover as cover
from . import run_city_inventory_credit as credit
from . import run_city_inventory_pace as pace
from . import run_city_isolated_rebound as rebound
from . import run_city_pace_diffusion as diffusion
from . import run_city_pace_partition as partition
from .city_credit import signal
from .city_direction import direction
from .city_size_vote import change
from .run_city_broad_winter import annual, broad
from .run_city_buyer_funds import latest

LAYERS = "UQTDZXN"


def groups(calls):
    result = defaultdict(dict)
    for name, rows in calls.items():
        for w in rows[-156:]:
            cities = {
                k: {"forecast_sign": {"X": c["forecast_sign"]["B"]}}
                for k, c in w["cities"].items()
            }
            result[w["origin"]][name] = {**w, "cities": cities}
    return result


def decide(
    f,
    k,
    cal,
    months,
    new,
    winter,
    pool,
    trends,
    record,
    votes,
    flow,
    counts,
    parts,
    nonrise,
):
    m = months[-1]
    here = cal[m][1][k]
    annual_product = None
    if winter:
        history = [add_months(m, i) for i in range(-11, 1)]
        annual_product = prod(round(cal[h][1][k] * 10) for h in history)
    weak = rebound.decide(f, k, pool, annual_product)["forecast_pct"]["B"]
    funds = momentum.decide(f, weak, here, trends)["forecast_pct"]
    down = downside.decide(f, funds)["forecast_pct"]
    stock = cover.decide(f, down, record)["forecast_pct"]
    local = brake.slowdown(cal, months, new, k) if any(votes) else 0
    last = direction(here - 100)
    slow = brake.decide(f, k, votes[0], local, last)["forecast_pct"]
    checked = inventory.decide(f, stock, slow, record, votes, local, last, k)
    prior = credit.decide(f, checked["forecast_pct"], flow)["forecast_pct"]
    peer = [v for city, v in votes[0].items() if city != k]
    fading = local < 0 and bool(peer) and 4 * peer.count(-1) >= 3 * len(peer)
    recent = months[-4:] if votes[0] else []
    ticks = [round(cal[h][1][k] * 10) for h in recent]
    builds = [new[str(h)[:7]]["ticks"][k][0] for h in recent]
    falling = all(trends.get(field) == -1 for field in momentum.FIELDS)
    step = pace.decide(
        f, prior, ticks, builds, fading, checked["gap"], falling, flow["sign"]
    )
    branch = step["branch"]
    gate = diffusion.decide(k, f, step["forecast_pct"], branch, counts)
    before = {**gate["forecast_pct"], "early": gate["early"]}
    n = partition.decide(k, f, before, branch, counts, parts, nonrise)["forecast_pct"][
        "B"
    ]
    pct = {a: f[a] for a in "UQTDZ"}
    pct.update(X=f["B"], N=n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(q) for k, q in pct.items()},
    }


def complete(calls, prices, ref, new, records, public):
    peers = groups(calls)
    parts = partition.panels(prices)
    out = {}
    for name, rows in calls.items():
        cal = prices[name]
        out[name] = []
        for w in rows:
            t, day = w["origin"], w["issued_on"]
            at = date.fromisoformat(day)
            m = date.fromisoformat(w["reference_month"] + "-01")
            months = [add_months(m, j) for j in range(-5, 1)]
            winter = broad(annual(ref, m, at))
            if cal[m][0] > at or (
                winter and any(cal[add_months(m, -i)][0] > at for i in range(12))
            ):
                raise ValueError("unpublished local evidence")
            pool = rebound.votes(peers[t], w) if winter else {}
            trends = momentum.changes(records, t, day)
            record = latest(records, t, day)
            votes = inventory.pools(cal, months, day, new, prices)
            flow = signal(public, at - timedelta(days=1))
            counts = diffusion.diffusion(prices, m, day)
            nonrise = (
                {
                    k
                    for group in prices.values()
                    for k, v in group[m][1].items()
                    if v <= 100
                }
                if counts
                else set()
            )
            cities = {
                k: decide(
                    c["forecast_pct"],
                    k,
                    cal,
                    months,
                    new,
                    winter,
                    pool,
                    trends,
                    record,
                    votes,
                    flow,
                    counts,
                    parts,
                    nonrise,
                )
                for k, c in w["cities"].items()
            }
            out[name].append({**w, "cities": cities})
    return out


def score(cal, w, original, check):
    target = date.fromisoformat(w["target_month"] + "-01")
    ready = max(cal[add_months(target, -i)][0] for i in range(6))
    if (
        any(
            w[k] != original[k]
            for k in ("origin", "issued_on", "target_month", "reference_month")
        )
        or str(ready) != original["label_ready"]
        or w["cities"].keys() != original["cities"].keys()
    ):
        raise ValueError("unmatched scoring calendar")
    for k, c in w["cities"].items():
        y = change(cal, target, 6, k)
        c.update(observed_pct=y, observed_sign=direction(y))
        if check:
            old = original["cities"][k]
            for a in LAYERS:
                if (
                    c["forecast_pct"][a] != old["forecast_pct"][a]
                    or c["forecast_sign"][a] != old["forecast_sign"][a]
                ):
                    raise ValueError(f"{w['origin']} {k} {a}: original forecast drift")
            if y != old["observed_pct"] or direction(y) != old["observed_sign"]:
                raise ValueError("original label drift")
    return {**w, "label_ready": str(ready)}
