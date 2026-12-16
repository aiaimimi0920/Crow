"""Test the source of peer support at the instant of a direction change."""

from collections import defaultdict
from datetime import date

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_pmi_return import phase
from .city_resale_churn import switches
from .city_resale_era import robust
from .city_resale_handoff import clocks
from .city_reversal_metrics import paired
from .run_city_early_cross import cold

ARMS = "NBDLEFC"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def snapshot(cal, info, keys):
    m = date.fromisoformat(info["reference_month"] + "-01")
    out = {}
    for k in keys:
        v = prices(cal, m, k, 3, info["issued_on"])
        out[k] = (direction(cold(v)), direction(v[-1] - 1000))
    return out


def suffix(old, new):
    side = direction(new["N"])
    if side * direction(old["N"]) != -1:
        raise ValueError("not a switch")
    layer = "N"
    for a in "XZDTQU" if "Q" in new else "U":
        if direction(old[a]) != -side or direction(new[a]) != side:
            break
        layer = a
    return layer


def decide(n, final, local, last, state):
    d, l = robust(final), robust(local)
    actions = {
        "D": d,
        "L": l,
        "B": d and l,
        "E": d and sum(local) <= 0,
        "F": d and robust(last),
        "C": d and state != "fresh",
    }
    return {
        "N": n,
        **{a: -n / 2 if ok else n for a, ok in actions.items()},
    }, f"{int(d)}{int(l)}"


def replay(windows, clock, book, ids, train):
    data, cal = book
    stage, seq, prior = data
    other = "initial" if stage == "revision" else "revision"
    previous = {w["origin"]: w for w in seq[other]}
    panel = prior["simple" if windows is prior["current"] else "joint"]
    forecasts = {w["origin"]: w["cities"] for w in panel}
    mapping = clocks(seq, stage)
    rows = []
    for w, old, now in switches(windows, data, ids):
        t = w["origin"]
        prev = mapping.get(t)
        cells = {}
        if prev is not None:
            before = snapshot(cal, previous[prev], ids)
            after = snapshot(cal, clock[t], ids)
            delta = {
                k: (
                    now[k] - old[k],
                    after[k][0] - before[k][0],
                    after[k][1] - before[k][1],
                )
                for k in ids
            }
        for k, c in w["cities"].items():
            side = now[k]
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["N"])
            event = None
            if prev is not None and old[k] * side < 0:
                state = phase(side, before[k][0], after[k][0])
                votes = [
                    [side * v[i] for j, v in delta.items() if ids[j] != ids[k]]
                    for i in range(3)
                ]
                p, kind = decide(f["N"], *votes, state)
                layer = suffix(forecasts[prev][k]["forecast_pct"], f)
                event = [kind, state, layer, *map(sum, votes)]
            cells[k] = {**project(c, p), "event": event}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        for k, c in w["cities"].items():
            event = c.get("event")
            if not event:
                continue
            kind, state, layer = event[:3]
            events.append([w["origin"], k, *event])
            for tag in (
                "all",
                kind,
                state,
                layer,
                kind + "_" + state,
                kind + "_" + layer,
            ):
                by[tag].append(c)
    return {
        "events": events,
        "slices": {
            tag: {
                "n": len(cs),
                "if_delay": sum(
                    -c["forecast_sign"]["N"] * c["observed_sign"] for c in cs
                ),
                "B": paired(cs, "B", "N"),
                "D": paired(cs, "D", "N"),
            }
            for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    for a in "LEFC":
        checks["beat_" + a] = stats["joint"]["all"]["pairs"]["B-" + a]["net"] > 0
    for name, g in stats.items():
        scores = g["all"]["scores"]
        checks[name + "_vs_D"] = (
            scores["B"]["hits"] > scores["D"]["hits"]
            and scores["B"]["mae_pp"] <= scores["D"]["mae_pp"]
        )
    return {}
