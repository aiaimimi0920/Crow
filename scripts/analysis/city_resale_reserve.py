"""Replace the peer pool completely, holding all forecast switches fixed."""

from collections import Counter, defaultdict
from math import fsum

from .city_fold_harness import project
from .city_resale_churn import draws, switches
from .city_resale_dualvote import snapshot
from .city_resale_era import robust
from .city_resale_handoff import clocks
from .city_reversal_metrics import paired

ARMS = "NBDPCFH"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def action(n, outside, rest, remote):
    local = outside + rest
    if not remote or not outside:
        raise ValueError("empty voter group")
    d, b = robust(outside), robust(remote)
    tests = {
        "D": d,
        "B": b,
        "P": robust(outside + remote),
        "C": d and b,
        "F": robust(local),
        "H": sum(remote) < 0,
    }
    counts = Counter(local + remote)
    chance = draws(tuple(counts[i] for i in range(-2, 3)), len(outside))["B"]
    return {"N": n, **{a: -n / 2 if q else n for a, q in tests.items()}}, {
        "pair": f"{int(d)}{int(b)}",
        "random": chance,
        "own_net": sum(outside),
        "remote_net": sum(remote),
    }


def changes(book, keys, then, now):
    old = snapshot(book, then, keys)
    new = snapshot(book, now, keys)
    return {k: new[k][0] - old[k][0] for k in keys}


def replay(windows, clock, book, ids, train):
    data, (own, remote) = book
    stage, seq, _ = data
    mapping = clocks(seq, stage)
    other = "initial" if stage == "revision" else "revision"
    previous = {w["origin"]: w for w in seq[other]}
    keys = remote[min(remote)]["ticks"].keys()
    if keys & ids.keys() or len(keys) + len(ids) != 68:
        raise ValueError("overlapping or incomplete pools")
    rows = []
    for w, old, now in switches(windows, data, ids):
        t = w["origin"]
        cells = {}
        if t in mapping:
            past = previous[mapping[t]]
            delta = changes(own, ids, past, clock[t])
            external = changes(remote, keys, past, clock[t])
        for k, c in w["cities"].items():
            s = now[k]
            n = c["forecast_pct"]["N"]
            p, info = dict.fromkeys(ARMS, n), None
            if t in mapping and old[k] * s < 0:
                outside = [s * v for j, v in delta.items() if ids[j] != ids[k]]
                rest = [s * v for j, v in delta.items() if j != k and ids[j] == ids[k]]
                p, info = action(n, outside, rest, [s * v for v in external.values()])
            cells[k] = {**project(c, p), "vote": info}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    batches = defaultdict(list)
    monthly = []
    for w in rows:
        net = 0
        for c in w["cities"].values():
            q = c.get("vote")
            if not q:
                continue
            s = c["forecast_sign"]["N"]
            by[q["pair"]].append(c)
            by["all"].append(c)
            batches[w["origin"], s].append(c)
            if c["forecast_sign"]["B"] != s:
                net -= s * c["observed_sign"]
        monthly.append(net)
    events = []
    for (t, s), cs in batches.items():
        new = {c["forecast_sign"]["B"] for c in cs}
        if len(new) != 1:
            raise ValueError("different calls for the same external ballot")
        if s not in new:
            events.append([t, s, len(cs), paired(cs, "B", "N")["net"]])
    all_rows = by["all"]
    return {
        "slices": {
            tag: {
                "n": len(cs),
                "if_delay": sum(
                    -c["forecast_sign"]["N"] * c["observed_sign"] for c in cs
                ),
                "by_side": {
                    str(side): sum(
                        -c["forecast_sign"]["N"] * side
                        for c in cs
                        if c["observed_sign"] == side
                    )
                    for side in (-1, 1)
                },
            }
            for tag, cs in by.items()
        },
        "random_n": fsum(c["vote"]["random"] for c in all_rows),
        "random_net": fsum(
            -c["vote"]["random"] * c["forecast_sign"]["N"] * c["observed_sign"]
            for c in all_rows
        ),
        "events": events,
        "omit_best": {
            str(n): sum(monthly)
            - max(sum(monthly[i : i + n]) for i in range(len(monthly) - n + 1))
            for n in (1, 6)
        },
    }


def extra_checks(stats, transfer, checks):
    for a in "PCFH":
        checks["beat_" + a] = stats["joint"]["all"]["pairs"]["B-" + a]["net"] > 0
    for name in ("primary", "external"):
        scores = stats[name]["all"]["scores"]
        checks[name + "_vs_D"] = (
            scores["B"]["hits"] > scores["D"]["hits"]
            and scores["B"]["mae_pp"] <= scores["D"]["mae_pp"]
        )
    return {}
