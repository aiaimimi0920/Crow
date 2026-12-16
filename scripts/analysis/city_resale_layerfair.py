"""Rebuild both electorates before switching on the final protected vote."""

from datetime import date
from math import comb, fsum

import numpy as np

from .city_direction import direction
from .city_resale_basketgap import draws
from .city_resale_rallyguard import strength
from .city_resale_signedrelease import SIGNING
from .city_resale_votetwin import CLOCK, poll

LAYERS = "VCHW"
KEYS = [
    "".join(a for i, a in enumerate(LAYERS) if m & (1 << i)) or "O" for m in range(16)
]


def channels(e, w, k, old):
    if not e:
        return 0
    if e["j"] != old or e["issued"] != w["issued_on"] or old >= 0:
        raise ValueError("different local candidate")
    if k not in SIGNING:
        return 0
    v = e["volume"]
    if v and v["published"] >= w["origin"]:
        raise ValueError("late signing report")
    volume = bool(v and v["rise"] and max(e["ticks"]) < 1000)
    return int(volume) + 2 * int(e["credit"])


def proof(pairs, w):
    m = date.fromisoformat(w["reference_month"] + "-01")
    out = {}
    for pair in pairs:
        r, n = (cal[m] for cal in pair)
        if max(r["public_by_day"], n["public_by_day"]) > w["issued_on"]:
            raise ValueError("late annual prices")
        pts = {k: (x[1], x[1] - n["ticks"][k][1]) for k, x in r["ticks"].items()}
        for k in pts:
            p = strength(pair, m, k, w["issued_on"], pts)
            out[k] = (p["up"] and p["leader"], p["ready"] and not p["up"])
    return out


def prepare(w, rows, events, annual):
    full, simple = {}, {}
    marks: dict[str, dict] = {}
    for group, u in rows.items():
        if any(w[a] != u[a] for a in CLOCK):
            raise ValueError("unmatched stage")
        for k, c in u["cities"].items():
            f = c["forecast_pct"]
            old = f["J"]
            e = events[group].pop((w["origin"], k), None)
            bits = channels(e, w, k, old)
            if bits:
                marks.setdefault(group, {})[k] = KEYS[bits]
            bits |= 4 * int(annual[k][0])
            values = [-old / 2 if old < 0 and mask & bits else old for mask in range(8)]
            if values[3] != f["B"] or values[7] != f["L"]:
                raise ValueError("unmatched leader or signing layer")
            if group == "market52":
                simple[k] = values
            else:
                parent = w["cities"][k]["forecast_pct"]
                if any(f[a] != parent[a] for a in "NL"):
                    raise ValueError("changed anchors")
                full[k] = values
    return full, simple, marks


def combine(full, simple, annual):
    # No local data from a disabled branch can remain in either vote.
    out = {k: v.copy() for k, v in full.items()}
    for mask in range(8):
        f, s = [
            poll({k: direction(model[k][mask]) for k in simple}, full)
            for model in (full, simple)
        ]
        for k, v in full.items():
            x = v[mask]
            turn = x > 0 and f[k] < 0 < s[k] and annual[k][1]
            out[k].append(-x / 2 if turn else x)
    return out


def replay(g, panels, local, pairs):
    events = {
        name: {(e["origin"], e["city"]): e for e in local[name]["ledger"]}
        for name in panels
    }
    if any(len(v) != len(local[k]["ledger"]) for k, v in events.items()):
        raise ValueError("duplicate signing record")
    tape = []
    for i, w in enumerate(g["windows"]):
        marks = {}
        if i < 19:
            calls = {k: [c["forecast_pct"]["N"]] * 16 for k, c in w["cities"].items()}
        else:
            annual = proof(pairs, w)
            rows = {key: seq[i - 19] for key, seq in panels.items()}
            full, simple, marks = prepare(w, rows, events, annual)
            if (
                set(simple) != set(g["groups"]["joint"])
                or full.keys() != w["cities"].keys()
            ):
                raise ValueError("different voters")
            calls = combine(full, simple, annual)
        for k, c in w["cities"].items():
            if calls[k][-1] != c["forecast_pct"]["J"]:
                raise ValueError("full model not reproduced")
            calls[k].append(c["forecast_pct"]["N"])
        tape.append({"origin": w["origin"], "local": marks, "calls": calls})
    if any(events.values()) or any(len(v) + 19 != len(tape) for v in panels.values()):
        raise ValueError("incomplete replay")
    return tape


def shapley(x):
    return {
        a: fsum(
            (x[m | bit] - x[m]) / (4 * comb(3, m.bit_count()))
            for m in range(16)
            if not m & bit
        )
        for a, bit in zip(LAYERS, (1, 2, 4, 8), strict=True)
    }


def summary(data):
    n = len(data)
    f = np.array([v for v, _ in data])
    y = np.array([c["observed_pct"] for _, c in data])[:, None]
    s = np.array([c["observed_sign"] for _, c in data])[:, None]
    h = (np.sign(f) == s).sum(axis=0).tolist()
    loss = np.abs(f - y).mean(axis=0).tolist()
    coverage = np.count_nonzero(f, axis=0)
    if not np.all(coverage == coverage[0]):
        raise ValueError("coverage drift")
    return {
        "n": n,
        "coverage": int(coverage[0]),
        "hits": dict(zip([*KEYS, "N"], h, strict=True)),
        "mae_pp": dict(zip([*KEYS, "N"], loss, strict=True)),
        "share_hits": shapley(h),
        "share_mae_pp": shapley(loss),
    }


def evaluate(g, tape):
    cities = list(g["groups"]["joint"]) + list(g["groups"]["market16"])
    groups = {**g["groups"], **{k: [k] for k in cities}}
    by: dict[str, dict] = {}
    for key, members in groups.items():
        by[key] = {}
        for period, start in [("all", 0 if key == "primary" else 19), ("recent", -70)]:
            data = [
                (r["calls"][k], w["cities"][k])
                for r, w in zip(tape[start:], g["windows"][start:], strict=True)
                for k in members
            ]
            by[key][period] = summary(data)
    changed = []
    for r, w in zip(tape, g["windows"], strict=True):
        for k, f in r["calls"].items():
            if f[12] != f[15]:
                changed.append(
                    [
                        r["origin"],
                        k,
                        f[12],
                        f[15],
                        w["cities"][k]["observed_sign"],
                        r["local"],
                    ]
                )
    return {
        "scores": by,
        "differences": changed,
        "batches": [r for r in tape if r["local"]],
    }


def compare(groups, results):
    main = groups["joint"]
    target = [main.index(k) for k in groups["primary"]]
    hits = np.array(
        [
            [
                [info["scores"][k]["recent"]["hits"][a] for a in ("N", "HW", "VCHW")]
                for k in main
            ]
            for info in results.values()
        ]
    )
    ref = hits[:, target].sum(axis=1)
    out: dict[str, dict] = {}
    for pool, choices in draws(groups):
        if pool == "main":
            continue
        z = hits[:, choices].sum(axis=2)
        out[pool] = {"n": len(choices)}
        for i, a in enumerate(("HW", "VCHW"), 1):
            gap = z[:, :, i] - ref[:, None, i]
            raw = np.all(gap >= 0, axis=0)
            gain = np.all(gap >= z[:, :, 0] - ref[:, None, 0], axis=0)
            out[pool][a] = [int(v.sum()) for v in (raw, gain, raw & gain)]
    return out
