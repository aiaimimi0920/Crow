"""Opposite monthly moves under past peer stress as a filter for consensus errors."""

from collections import Counter
from datetime import date
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_resale_modelclash import align, stress

ARMS = "SACPLD"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N")


def contrary(ticks, side):
    return side * (prod(2 * v + side for v in ticks) - 2000**3) < 0


def ranks(direction, i, side):
    # Reuse the target's peer mask even for the cyclic placebo.
    same = direction == side
    opposite = direction == -side

    def mask(x):
        return 3 * (x.sum(axis=1) - x[:, i]) >= 2 * (x.shape[1] - 1)

    hot, cold = mask(same), mask(opposite)
    if hot.sum() < 6:
        return None

    def wins(v, j):
        return int((v < v[j]).sum())

    counts = opposite[hot].sum(axis=0)
    return [
        int(hot.sum()),
        int(cold.sum()),
        int(counts[i]),
        wins(counts, i),
        wins(opposite.sum(axis=0), i),
        wins(opposite[cold].sum(axis=0), i) if cold.sum() >= 6 else None,
        wins(counts, (i + 1) % len(counts)),
    ]


def decide(c, stats=None):
    f = c["forecast_pct"]
    offers = dict.fromkeys(ARMS, f["K"])
    if stats is not None:
        offers["A"] = -f["K"] / 2
        for arm, wins in zip("SCPL", stats[3:], strict=True):
            if wins is not None and 4 * wins >= 3 * 51:
                offers[arm] = offers["A"]
                if arm == "S":
                    offers["D"] = f["K"] / 2
    return {**project(c, {**f, **offers}), "history": stats}


def replay(rows, other, cal):
    seq = []
    keys = sorted(rows[0]["cities"])
    for w, v in zip(rows, other, strict=True):
        align(w, v)
        if (
            len(keys) != 52
            or sorted(w["cities"]) != keys
            or sorted(v["cities"]) != keys
        ):
            raise ValueError("unmatched consensus panel")
        m = date.fromisoformat(w["reference_month"] + "-01")
        signs = {
            k: c["forecast_sign"]["K"]
            for k, c in w["cities"].items()
            if c["forecast_sign"]["K"] == v["cities"][k]["forecast_sign"]["K"] != 0
        }
        votes = Counter(signs.values())
        stats = {}
        if add_months(m, -62) >= min(cal) and max(votes.values(), default=0) >= 35:
            ticks = [prices(cal, m, k, 63, w["issued_on"]) for k in keys]
            past = np.sign(np.asarray(ticks)[:, :60].T - 1000)
            for i, k in enumerate(keys):
                s = signs.get(k)
                if s and votes[s] >= 35 and contrary(ticks[i][-3:], s):
                    stats[k] = ranks(past, i, s)
        cells = {k: decide(c, stats.get(k)) for k, c in w["cities"].items()}
        seq.append({**w, "cities": cells})
    return seq


def subset(rows, index):
    seq = []
    for w in rows:
        t = w["origin"]
        if not index or t < min(index):
            cs = {k: decide(c) for k, c in w["cities"].items()}
        else:
            align(w, index[t])
            cs = {k: index[t]["cities"][k] for k in w["cities"]}
            if any(
                cs[k]["forecast_pct"][a] != c["forecast_pct"][a]
                for k, c in w["cities"].items()
                for a in "KN"
            ):
                raise ValueError("changed calls in subset")
        seq.append({**w, "cities": cs})
    return seq


def audit(rows):
    tape = []
    for w in rows:
        for k, c in w["cities"].items():
            if c["history"] is None:
                continue
            flags = c["forecast_sign"]
            picks = "".join(a for a in ARMS if flags[a] != flags["K"])
            tape.append(
                [
                    w["issued_on"],
                    w["reference_month"],
                    k,
                    picks,
                    c["history"],
                    flags["K"],
                    c["observed_sign"],
                ]
            )
    return {
        "ledger": tape,
        "S-K": stress(rows, "S", "K"),
        "K-N": stress(rows, "K", "N"),
    }


def first_action(ledgers):
    seen = set()
    net = 0
    for _, m, k, picks, _, s, y in sorted(row for ledger in ledgers for row in ledger):
        if "S" in picks and (m, k) not in seen:
            net -= s * y
            seen.add((m, k))
    return {"n": len(seen), "net": net}


def evaluate(seq, parent, key):
    out = {}
    gates = {}
    for tag, rows in (("all", seq), ("recent", seq[-70:])):
        z = summarize(rows, PAIRS)
        if any(z["scores"][a] != parent[tag]["scores"][a] for a in "KN"):
            raise ValueError("different frozen forecasts")
        stats = z["audit"] = audit(rows)
        if len(stats["ledger"]) != sum(
            z["pairs"]["A-K"][a] for a in ("gained", "lost")
        ) + sum(row[-1] == 0 for row in stats["ledger"]):
            raise ValueError("wrong number of eligible calls")
        out[tag] = z
        if key.startswith("market"):
            if stats["ledger"] or any(z["scores"][a] != z["scores"]["K"] for a in ARMS):
                raise ValueError("unexpected control changes")
        else:
            gates[tag] = all(
                z["pairs"][a]["net"] > 0 and z["pairs"][a]["mae_delta_pp"] <= 0
                for a in ("S-K", "S-N")
            )
    if not gates:
        return {**out, "gates": {"unchanged_control": True}}
    s = out["all"]["audit"]["S-K"]
    gates["stress"] = (
        min(s["outside"], s["drop_two"], s["drop_city"], s["spaced"], *s["phases"]) > 0
    )
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    if key == "joint":
        gates["controls"] = all(
            s["net"] > out["all"]["pairs"][a + "-K"]["net"] for a in "ACPL"
        )
    return {**out, "gates": gates}
