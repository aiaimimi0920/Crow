"""Compare a single price slope and orthogonal slopes fixed for calendar half-years."""

from collections import defaultdict
from math import fsum, prod
from statistics import mean

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_fernpeer import changes, passes, stack
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import accept, outcomes, periods, score, settle
from .city_resale_whmix import month


def split(points):
    overall = mean(x for _, x in points)
    sides = {d: mean(x for h, x in points if h == d) for d in {h for h, _ in points}}
    return [[overall, sides[d] - overall, x - sides[d], x] for d, x in points]


def block(t):
    return t[:4] + ("-01" if t[5:7] < "07" else "-07")


def moments(points, residuals):
    rows = list(zip(split(points), residuals, strict=True))
    return [
        [
            mean(x[j] * x[j] for x, _ in rows),
            *(mean(x[j] * y[i] for x, y in rows) for i in range(2)),
        ]
        for j in range(4)
    ]


def fit(months):
    if len(months) < 12:
        return None
    out = []
    for col in zip(*months, strict=True):
        n, a, b = [fsum(values) for values in zip(*col, strict=True)]
        out.append([a / (n + 0.25), b / (n + 0.25)])
    return out


def observed(t, batch, cells, cutoff, cal):
    ms = periods(t)
    if any(str(cal[m][0]) >= cutoff for m in ms):
        raise ValueError("price table not settled at block opening")
    points = []
    residuals = []
    for k, p, u in batch:
        f = cells[k]["R"]
        y = (prod(cal[m][1][k] for m in ms) - 10**18) / 10**16
        points.append((direction(f), u - 0.5))
        residuals.append([a - b for a, b in zip(outcomes(f, y), p, strict=True)])
    return moments(points, residuals)


def predict(base, x, coeff):
    if coeff is None:
        return None, None, ""

    def risk(i, index):
        y = base[i][2] + fsum(x[j] * coeff[j][i] for j in index)
        return round(max(0.0, min(1.0, y)), 12)

    p = [[base[i][2], risk(i, [3]), risk(i, [0, 1, 2])] for i in range(2)]
    aux = {"common": risk(0, [0, 1]), "city": risk(0, [2]), "raw": p[0][0]}
    actions = "".join(
        a
        for a, v in zip("PBCD", (p[0][2], p[0][1], p[0][2], p[1][2]), strict=True)
        if v > 0.5
    )
    return p, aux, actions


def calibrate(rows, trace, tape, windows, cal):
    by_date = {t: cells for t, _, cells in tape}
    openings = {w["origin"][:7]: w for w in windows}
    active = defaultdict(list)
    for t, k, p, u in trace:
        active[t].append((k, p, u))
    pending = sorted(active, reverse=True)
    history = []
    latest = None
    fits = {}
    for r in rows:
        t = r["origin"]
        b = block(t)
        if b not in fits:
            w = openings[b]
            cutoff = w["issued_on"]
            ref = w["reference_month"]
            if cutoff > r["issued"] or ref > r["month"]:
                raise ValueError("future coefficient block")
            while pending and month(pending[-1], 6) < ref:
                latest = pending.pop()
                history.append(
                    observed(latest, active[latest], by_date[latest], cutoff, cal)
                )
            fits[b] = {
                "issued": cutoff,
                "ref": ref,
                "n": len(history),
                "last": latest,
                "coef": fit(history),
            }
        peers = [
            (direction(by_date[t][k]["R"]), u - 0.5) for k, _, u in active.get(t, [])
        ]
        x = split([*peers, (r["h"], r["rank"] - 0.5)])[-1]
        p, aux, flags = predict(r["base"], x, fits[b]["coef"])
        r.update(
            block=b, peer_turns=len(peers), components=x, p=p, aux=aux, actions=flags
        )
    return fits


def metrics(rows):
    return [
        len(rows),
        sum(r["net"] for r in rows),
        sum(r["adverse"] for r in rows),
        fsum(r["delta"] for r in rows),
    ]


def contrast(rows):
    ready = [r for r in rows if r["p"] is not None]
    groups = defaultdict(list)
    for r in ready:
        groups[r["block"]].append(r)
    blocks = {
        b: {a: metrics([r for r in part if a in r["actions"]]) for a in "PB"}
        for b, part in groups.items()
    }
    gains = [v["P"][1] - v["B"][1] for v in blocks.values()]
    return {
        "blocks": blocks,
        "drop_best": sum(gains) - max([0, *gains]),
        "aux": {
            a: metrics([r for r in ready if r["aux"][a] > 0.5])
            for a in ("raw", "common", "city")
        },
    }


def evaluate(seq, keys, rows, cal, targets, prior, ref):
    settle(rows, targets, cal)
    q = score(seq, keys, targets, rows, prior)
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        v = q[tag]
        if v["scores"]["J"] != prior[tag]["scores"]["J"]:
            raise ValueError("changed baseline")
        v["previous"] = ref[tag]["scores"]["P"]
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v["changes"] = changes(part)
        v["outside"] = changes([r for r in part if r["origin"][:7] != "2021-07"])
        v["contrast"] = contrast(part)
    return q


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
            for r, a in zip(rows, prior["ledger"], strict=True):
                if any(
                    r[j] != a[j]
                    for j in ("origin", "city", "rank", "base", "bits", "R")
                ):
                    raise ValueError("changed peer input")
            fits = calibrate(rows, trace, tape, g["windows"], cal)
            targets = labels(g["windows"], cal)
            q = z[group] = evaluate(
                seq, keys, rows, cal, targets, prior, reference[s][group]
            )
            q["fits"] = fits
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            z["checks"][group + "_P"] = (
                passes(q) and q["all"]["contrast"]["drop_best"] > 0
            )
            for a in "CD":
                z["checks"][group + "_" + a] = accept(q, a)
    return out
