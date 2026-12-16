"""Forecast Q vulnerability under two local price scenarios."""

from collections import defaultdict
from datetime import date
from itertools import pairwise
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_overlay import LAYERS
from .city_resale_vetoshare import gain, spread

PAIRS = ("J-N", "B-N", "B-J", "F-J", "H-J", "P-J", "R-J")


def support(votes):
    x, y, z = votes
    return x + 2 * y + 4 * z


def risk(u, votes):
    return bool(direction(u)) and (
        abs(u) < 0.3 or (votes is not None and direction(u) * support(votes) <= 7)
    )


def verify(f, high, net, signals, m):
    u = f["U"]
    side = direction(u)
    macro = (
        m >= date(2013, 6, 1)
        and not high
        and net * side > 0
        and all(signals[k] == -side for k in "SWC")
    )
    if f["Q"] != (-u / 2 if (high and net * side < 0) or macro else u):
        raise ValueError("unmatched Q layer")


def shadow(ticks, votes, side, repeat):
    _, b, c = ticks
    _, y, z = votes
    delta = b * c * (c if repeat else 1000) - 10**9
    return side * delta > 0 and (
        abs(delta) < 3_000_000 or side * support((y, z, z if repeat else 0)) <= 7
    )


def strategy(f, ticks, votes, eligible, net, prior):
    j = f["J"]
    side = direction(j)
    calls = {"J": j, "N": f["N"], **dict.fromkeys("BFHPR", j)}
    if (
        not eligible
        or direction(f["U"]) != side
        or votes is None
        or risk(f["U"], votes)
    ):
        return calls
    flat = shadow(ticks, votes, side, False)
    hold = shadow(ticks, votes, side, True)
    against = net * side < 0
    flags = {
        "B": against and flat and hold,
        "F": against and flat,
        "H": against and hold,
        "R": against,
        "P": (2 * net - prior) * side < 0 and flat and hold,
    }
    calls.update({k: -j / 2 for k, yes in flags.items() if yes})
    return calls


def read(cal, peer, bands, m, day, groups):
    months = [add_months(m, j) for j in (-2, -1, 0)]
    if (
        any(cal[d]["public_by_day"] > day for d in months)
        or peer[m]["public_by_day"] > day
    ):
        raise ValueError("unpublished price")
    if cal[m]["ticks"].keys() & peer[m]["ticks"].keys():
        raise ValueError("overlapping basket")
    net = sum(direction(v[0] - 1000) for v in peer[m]["ticks"].values())
    data = {}
    for group in groups:
        complete = all(None not in bands[d][k] for d in months for k in group)
        for k in group:
            if k in data:
                raise ValueError("overlapping groups")
            data[k] = (
                [sum(direction(x - 1000) for x in bands[d][k]) for d in months]
                if complete
                else None
            )
    if data.keys() != cal[m]["ticks"].keys():
        raise ValueError("missing price groups")
    return net, data


def replay(rows, cal, peer, bands, groups, source):
    seq = []
    prev = {}
    prior = 0
    for w in rows:
        m = date.fromisoformat(w["reference_month"] + "-01")
        day = w["issued_on"]
        if seq and (
            seq[-1]["issued_on"] >= day
            or str(add_months(m, -1))[:7] != seq[-1]["reference_month"]
            or add_months(date.fromisoformat(seq[-1]["origin"]), 1).isoformat()
            != w["origin"]
        ):
            raise ValueError("nonconsecutive issues")
        net, data = read(cal, peer, bands, m, day, groups)
        base, meta = source[w["origin"]] if source is not None else (None, None)
        if meta is not None and any(
            w[a] != meta[a]
            for a in ("origin", "issued_on", "reference_month", "target_month")
        ):
            raise ValueError("unmatched finance clock")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            high = risk(f["U"], data[k])
            ticks = prices(cal, m, k, 3, day)
            side = direction(f["J"])
            ok = bool(
                side
                and add_months(m, -11) >= min(cal)
                and prev.get(k) == (side, side)
                and side == direction(f["N"])
            )
            layer = None
            if base is not None:
                raw = base[k]["forecast_pct"]
                if any(raw[a] != f[a] for a in "UN"):
                    raise ValueError("different original call")
                verify(raw, high, net, meta["votes"], m)
                path = [
                    b
                    for a, b in pairwise(LAYERS)
                    if direction(raw[a]) != direction(raw[b])
                ]
                layer = path[-1] if path else "U"
            p = strategy(f, ticks, data[k], ok, net, prior)
            cells[k] = {
                **project(c, p),
                "eligible": ok,
                "high": high,
                "layer": layer,
                "net": net,
                "quarter": direction(prod(ticks) - 10**9),
            }
        prev = {
            k: (c["forecast_sign"]["N"], c["forecast_sign"]["J"])
            for k, c in cells.items()
        }
        prior = net
        seq.append({**w, "cities": cells})
    return seq


def settlement(c, later):
    s = c["forecast_sign"]["J"]
    if later is None:
        return "missing"
    if later["layer"] is None:
        return "simple"
    if later["forecast_sign"]["N"] != -s or later["quarter"] == -s:
        return "other"
    if later["layer"] != "Q":
        return "not_Q"
    return "_".join(
        (
            "risk" if later["high"] else "macro",
            "opposed" if s * c["net"] < 0 else "notopposed",
            "high" if c["high"] else "low",
        )
    )


def audit(rows):
    steps = defaultdict(list)
    for i, w in enumerate(rows):
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            for b in "JN":
                if f["B"] != f[b]:
                    steps["B-" + b].append((i, k, gain(c, "B", b)))
            if not c["eligible"]:
                continue
            later = rows[i + 1]["cities"][k] if i + 1 < len(rows) else None
            tag = settlement(c, later)
            s = f["J"]
            event = (i, k, -s * c["observed_sign"])
            steps["pool_" + tag].append(event)
            if f["B"] != s:
                steps["B_" + tag].append(event)
            if later is None or later["layer"] is None:
                continue
            for key, local, market in (
                ("next_basket", c, later),
                ("next_local", later, c),
                ("both", later, later),
            ):
                if (
                    local["high"]
                    and local["forecast_sign"]["U"] == s
                    and s * market["net"] < 0
                ):
                    steps[key].append(event)
                    if tag.startswith("risk_"):
                        steps[key + "_caught"].append(event)
    return {"steps": {k: spread(v) for k, v in steps.items()}}
