"""Identify the source of the switch before using commercial prices to delay it."""

from collections import defaultdict

from . import city_resale_rolloff as trend
from .city_fold_harness import project
from .city_resale_ceiling import band
from .city_resale_dualvote import snapshot, suffix
from .city_reversal_metrics import paired

ARMS = "NBDFRO"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def classify(before, after, side):
    if not before or not after:
        return "zero"
    if after != side:
        return "opposed"
    return "return" if before == side else "fresh"


def replay(windows, clock, book, ids, train):
    data, (resale, _) = book
    old = {w["origin"]: w for w in data[1]["initial"]}
    panel = data[2]["simple" if windows is data[2]["current"] else "joint"]
    ref = {w["origin"]: w["cities"] for w in panel}
    baseline = trend.replay(windows, clock, book, ids, train)
    rows = []
    for w, row in zip(windows, baseline, strict=True):
        t = w["origin"]
        changed = {
            k
            for k, c in row["cities"].items()
            if c["forecast_sign"]["B"] != c["forecast_sign"]["N"]
        }
        before = snapshot(resale, old[t], changed)
        now = snapshot(resale, clock[t], changed)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["N"])
            record = None
            if k in changed:
                z = row["cities"][k]
                side = z["forecast_sign"]["N"]
                state = classify(before[k][0], now[k][0], side)
                layer = suffix(ref[t][k]["forecast_pct"], f)
                prior = z["forecast_pct"]["B"]
                p["D"] = prior
                p["F" if state == "fresh" else "B"] = prior
                if state == "return":
                    p["R"] = prior
                if now[k][0] != side:
                    p["O"] = prior
                record = [side, state, layer, -side * c["observed_sign"]]
            cells[k] = {**project(c, p), "path": record}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        for label in trend.periods(t):
            by[label].extend(w["cities"].values())
        for k, c in w["cities"].items():
            detail = c.get("path")
            if detail:
                _, state, layer, _ = detail
                events.append([t, k, *detail])
                for name in ("all", band(c), state, "layer_" + layer):
                    by[name].append(c)
    return {
        "events": events,
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }


def match(main, market):
    def index(g):
        result = {}
        for t, k, s, _, _, gain in g["audit"]["events"]:
            if (t, k) in result:
                raise ValueError("duplicate action")
            result[t, k] = s, gain
        return result

    a, b = index(main), index(market)
    out = {
        key: {"count": 0, "main": 0, "market": 0}
        for key in ("same", "opposite", "main_only", "market_only")
    }
    for row in a.keys() | b.keys():
        if row in a and row in b:
            x, y = a[row], b[row]
            if x[0] * x[1] != y[0] * y[1]:
                raise ValueError("inconsistent truth")
            key = "same" if x[0] == y[0] else "opposite"
        else:
            key = "main_only" if row in a else "market_only"
        out[key]["count"] += 1
        out[key]["main"] += a.get(row, (0, 0))[1]
        out[key]["market"] += b.get(row, (0, 0))[1]
    for name, g, actions in (("main", main, a), ("market", market, b)):
        p = g["pairs"]["D-N"]
        if sum(v[name] for v in out.values()) != p["net"] or len(actions) != p[
            "gained"
        ] + p["lost"] + sum(v == 0 for _, v in actions.values()):
            raise ValueError("unreconciled interventions")
    return out


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    return {
        "matched": {
            p: match(stats["joint"][p], transfer["market52"][p])
            for p in ("all", "recent")
        }
    }
