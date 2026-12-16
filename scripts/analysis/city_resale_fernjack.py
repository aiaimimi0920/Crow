"""Delete calendar blocks from already observable training history, never evaluation rows."""

from collections import defaultdict
from datetime import date
from itertools import product
from math import prod

import numpy as np

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_fernfold import impact
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import accept, features, outcomes, periods, score
from .city_resale_whmix import month

TRIPLES = np.array(list(product(range(3), range(3, 6), range(6, 9))))


def number(t):
    d = date.fromisoformat(t)
    return 12 * d.year + d.month


def samples(tape, g, s, donors, cal):
    result = {}
    spans = {}
    previous = {}
    for i, (t, day, now) in enumerate(tape):
        if i >= 20:
            ms = history(cal, g["windows"][i], 2 if s == "initial" else 1)
            prices = {k: [cal[m][1][k] for m in ms] for k in donors}
            swings = [
                k
                for k in donors
                if direction(now[k]["R"]) * direction(previous[k]["R"]) < 0
            ]
            if swings:
                result[t] = (
                    day,
                    [
                        (
                            k,
                            features(previous, now, spans, prices, donors, k),
                            now[k]["R"],
                        )
                        for k in swings
                    ],
                )
        spans = {
            k: spans.get(k, 0) + 1
            if k in previous
            and direction(now[k]["R"]) * direction(previous[k]["R"]) == 1
            else 1
            for k in donors
        }
        previous = now
    return result


def mature(source, t, day, ref, cal, cache):
    if t not in source or month(t, 6) >= ref:
        return
    issued, rows = source.pop(t)
    ms = periods(t)
    if issued >= day or any(str(cal[m][0]) >= day for m in ms):
        raise ValueError("unsettled history")
    batch = []
    for k, bits, f in rows:
        y = (prod(cal[m][1][k] for m in ms) - 10**18) / 10**16
        batch.append((k, bits, *outcomes(f, y)))
    cache[t] = batch


def summary(batch, bits):
    data = np.array([x for _, x, _, _ in batch])
    labels = np.array([[1, a, b] for _, _, a, b in batch])
    matches = (data == bits)[:, TRIPLES].all(axis=2)
    return np.vstack([labels.sum(axis=0), matches.T @ labels]) / len(batch)


def probabilities(sums):
    priors = sums[:, 0, 1:] / sums[:, 0, :1]
    leaves = (sums[:, 1:, 1:] + 2 * priors[:, None, :]) / (sums[:, 1:, :1] + 2)
    return leaves.mean(axis=1)


def stress(cache, bits, ref, snap):
    times = list(cache)
    n = len(times)
    if snap["months"] != n or snap["last"] != (times[-1] if times else None):
        raise ValueError("training clock mismatch")
    if n < 12:
        if snap["p"] is not None:
            raise ValueError("premature estimate")
        return None
    mats = np.stack([summary(batch, bits) for batch in cache.values()])
    total = mats.sum(axis=0)
    base = [a[2] for a in snap["p"]]
    if not np.allclose(base, probabilities(total[None])[0], atol=6e-13, rtol=0):
        raise ValueError("different risk")
    fresh = month(times[-1], 7) == ref
    result = {
        "base": base,
        "fresh": fresh,
        "new": base if not fresh else None,
        "latest": None,
    }
    ids = np.array([number(t) for t in times])
    cumulative = np.concatenate([np.zeros_like(total[None]), np.cumsum(mats, axis=0)])
    for key, width in (("one", 1), ("six", 6)):
        ends = np.arange(ids[0], ids[-1] + width)
        low = np.searchsorted(ids, ends - width + 1)
        high = np.searchsorted(ids, ends, side="right")
        keep = high > low
        high, low = high[keep], low[keep]
        remaining = n - high + low
        if remaining.min() < 12:
            result[key] = None
            continue
        values = probabilities(total - cumulative[high] + cumulative[low])
        probs = [[round(float(x), 12) for x in row] for row in values]
        result[key] = []
        for i in (0, 1):
            j = min(range(len(probs)), key=lambda j, i=i: probs[j][i])
            result[key].append([probs[j][i], times[low[j]], times[high[j] - 1]])
        if width == 1:
            result["latest"] = probs[-1]
            if fresh:
                result["new"] = probs[-1]
    return result


def confirmed(info, key, i):
    if not info or info["base"][i] <= 0.5 or info[key] is None:
        return False
    v = info[key][i]
    return (v[0] if key in ("one", "six") else v) > 0.5


def action(own, alt):
    def both(key, i):
        return all(confirmed(x, key, i) for x in (own, alt))

    return (
        ("P" if both("six", 0) else "")
        + ("B" if both("one", 0) else "")
        + ("C" if both("six", 0) else "")
        + ("D" if both("six", 1) else "")
    )


def evaluate(tape, g, s, streams, cal, records):
    names = [s, "revision" if s == "initial" else "initial"]
    pending = [streams[name].copy() for name in names]
    caches = [{}, {}]
    table = defaultdict(list)
    for r in records:
        table[r["origin"]].append(r)
    rows = []
    for (t, day, _), w in zip(tape, g["windows"], strict=True):
        ref = w["reference_month"]
        for stream, cache in zip(pending, caches, strict=True):
            while stream:
                u = next(iter(stream))
                if month(u, 6) >= ref:
                    break
                mature(stream, u, day, ref, cal, cache)
        memo = {}
        for r in table.pop(t, []):
            if r["issued"] != day or r["month"] != ref:
                raise ValueError("unmatched decision")
            bits = tuple(r["bits"])
            if bits not in memo:
                memo[bits] = [
                    stress(cache, bits, ref, r[key])
                    for cache, key in zip(caches, ("own", "alt"), strict=True)
                ]
            tests = memo[bits]
            rows.append({**r, "stress": tests, "actions": action(*tests)})
    if table:
        raise ValueError("unknown decision")
    return rows


def replay(panel, old, cal, parent, reference):
    tapes = {s: calls(g, old[s], s, cal) for s, g in panel.items()}
    out = {s: {"checks": {"independent": False}} for s in tapes}
    for group in GROUPS:
        donor = "market16" if group == "other48" else "other48"
        streams = {
            s: samples(tapes[s], g, s, g["groups"][donor], cal)
            for s, g in panel.items()
        }
        for s, g in panel.items():
            base = parent[s][group]
            rows = evaluate(tapes[s], g, s, streams, cal, base["ledger"])
            targets = labels(g["windows"], cal)
            seq = tapes[s] if group == "primary" else tapes[s][19:]
            q = out[s][group] = score(seq, g["groups"][group], targets, rows, base)
            for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
                v = q[tag]
                if v["risk"] != base[tag]["risk"]:
                    raise ValueError("unexpected recalibration")
                v["previous"] = reference[s][group][tag]["scores"]["P"]
                v["own"] = {
                    k: impact(
                        [
                            r
                            for r in rows
                            if r["origin"] >= seq[i][0]
                            and confirmed(r["stress"][0], k, 0)
                        ]
                    )
                    for k in ("base", "one", "six", "latest", "new")
                }
                v["own_risk"] = base[tag]["own_risk"]
        all_rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(all_rows, "P")
            q["single"] = dedup(all_rows, "B")
            for a in "PCD":
                z["checks"][group + "_" + a] = accept(q, a) and (
                    a != "P" or q["all"]["risk"][0]["row"][2] < q["all"]["own_risk"]
                )
    return out
