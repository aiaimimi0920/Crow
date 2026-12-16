"""Contradictions between current direction and cross-market ordinal forecasts."""

from collections import Counter
from fractions import Fraction

import numpy as np

from .city_direction import direction
from .city_resale_flatfill import history


def cell(c, others, tick):
    f = {a: c["forecast_pct"][a] for a in "NLJ"}
    s = direction(f["J"])
    alert = s * (tick - 1000) < 0
    n = len(others)
    count = last = 0
    if n and c["rank"]:
        count, last = (sum(s * (r[a] - c["rank"][a]) > 0 for r in others) for a in "PB")
    broad = 2 * count > n
    p = broad and alert
    flags = (p, broad, p and s > 0, p and s < 0, alert and 2 * last > n)
    f.update(
        {a: -f["J"] / 2 if on else f["J"] for a, on in zip("PABCD", flags, strict=True)}
    )
    signs = {a: direction(v) for a, v in f.items()}
    if len(set(map(bool, signs.values()))) != 1:
        raise ValueError("coverage changed")
    return {
        "forecast_pct": f,
        "forecast_sign": signs,
        "observed_pct": c["observed_pct"],
        "observed_sign": c["observed_sign"],
        "rank": c["rank"],
        "opposite": n,
        "inverted": count,
        "monthly": last,
        "alert": alert,
    }


def replay(g, cal, lag):
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        cells = {}
        for tag in ("primary",) if i < 19 else ("joint", "market16"):
            rows = {k: w["cities"][k] for k in g["groups"][tag]}
            if len({bool(c["rank"]) for c in rows.values()}) != 1:
                raise ValueError("partial ranks")
            teams = {
                s: [c["rank"] for c in rows.values() if c["forecast_sign"]["J"] == s]
                for s in (-1, 1)
            }
            for k, c in rows.items():
                peers = teams.get(-c["forecast_sign"]["J"], [])
                cells[k] = cell(c, peers, cal[m][1][k])
        if cells.keys() != w["cities"].keys():
            raise ValueError("changed panel")
        tape.append(
            {k: w[k] for k in ("origin", "reference_month", "issued_on")}
            | {"cities": cells}
        )
    return tape


def missed(seq):
    out: Counter[str] = Counter()
    for w in seq:
        for c in w["cities"].values():
            s = c["forecast_sign"]["J"]
            if s * c["observed_sign"] != -1:
                continue
            status = (
                "unranked"
                if not c["rank"]
                else "no_peer"
                if not c["opposite"]
                else "no_inversion"
                if not c["inverted"]
                else "reachable"
            )
            out[status] += 1
            if status == "no_peer":
                out["missed_rise" if s < 0 else "missed_fall"] += 1
    return dict(out)


def opportunity(g, tag, local):
    rows = g["windows"] if tag == "primary" else g["windows"][19:]
    for i, w in enumerate(rows):
        for k in g["groups"][tag]:
            c = w["cities"][k]
            if not c["inverted"] or (local and not c["alert"]):
                continue
            y = c["observed_pct"]
            j = c["forecast_pct"]["J"]
            yield (
                i,
                w["origin"][:4],
                k,
                1 if j < 0 else -1,
                Fraction(c["inverted"], c["opposite"]),
                -c["forecast_sign"]["J"] * c["observed_sign"],
                abs(-j / 2 - y) - abs(j - y),
                i >= len(rows) - 70,
            )


def curve(rows, side, levels):
    where = {v: i for i, v in enumerate(levels)}
    x = np.zeros((len(levels), 4))
    for _, _, _, sign, ratio, net, loss, recent in rows:
        if sign == side:
            x[where[ratio]] += (net, net * recent, loss, loss * recent)
    # Strictly greater: tied actions drop out at the breakpoint itself.
    return np.vstack([np.cumsum(x[:0:-1], axis=0)[::-1], np.zeros(4)])


def durable(rows, up, down):
    years: Counter[str] = Counter()
    next_step: dict[str, int] = {}
    spaced = 0
    for i, year, k, sign, ratio, net, _, _ in rows:
        if ratio <= (up if sign == 1 else down):
            continue
        years[year] += net
        if i >= next_step.get(k, 0):
            next_step[k] = i + 6
            spaced += net
    return spaced > 0 and sum(sorted([0, 0, *years.values()])[:-2]) > 0


def frontier(results, required, local):
    sets = {
        (s, k): list(opportunity(g, k, local))
        for s, g in results.items()
        for k in g["groups"]
    }
    up, down = (
        sorted(
            {Fraction(0), Fraction(1)}
            | {r[4] for rows in sets.values() for r in rows if r[3] == sign}
        )
        for sign in (1, -1)
    )
    shape = (len(up), len(down))
    good: np.ndarray = np.ones(shape, dtype=bool)
    recent = good.copy()
    mae = good.copy()
    ceiling: dict[str, dict[str, int]] = {}
    for (s, k), rows in sets.items():
        a, b = curve(rows, 1, up), curve(rows, -1, down)
        ceiling.setdefault(s, {})[k] = int(a[:, 0].max() + b[:, 0].max())
        if k not in required:
            continue
        good &= a[:, None, 0] + b[None, :, 0] > 0
        recent &= a[:, None, 1] + b[None, :, 1] >= 0
        for j in (2, 3):
            mae &= a[:, None, j] + b[None, :, j] <= 0
    recent &= good
    mae &= recent
    robust = sum(
        all(
            durable(rows, up[i], down[j])
            for (_, k), rows in sets.items()
            if k in required
        )
        for i, j in np.argwhere(mae)
    )
    return {
        "up": len(up),
        "down": len(down),
        "pairs": len(up) * len(down),
        "positive": int(good.sum()),
        "recent": int(recent.sum()),
        "mae": int(mae.sum()),
        "robust": robust,
        "ceiling": ceiling,
    }
