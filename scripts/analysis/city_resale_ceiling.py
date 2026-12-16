"""Separate changes in the number of supporters from a continuing majority."""

from collections import defaultdict

from .city_fold_harness import project
from .city_resale_churn import switches
from .city_resale_dualvote import snapshot
from .city_resale_era import robust
from .city_reversal_metrics import paired

ARMS = "NBDACLMHE"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def ballot(before, after, key, side):
    peers = [j for j in before if j != key]

    def support(panel, i):
        return sum(panel[j][i] == side for j in peers)

    delta = [side * (after[j][0] - before[j][0]) for j in peers]
    if not robust(delta):
        return None
    return (
        len(peers),
        support(before, 0),
        support(after, 0),
        support(before, 1),
        support(after, 1),
    )


def protect(votes, s):
    count, a, b, x, y = votes
    majority = 2 * min(a, b) > count
    return {
        "B": majority,
        "D": False,
        "A": s > 0 and majority,
        "C": s < 0 and majority,
        "L": 2 * b > count,
        "M": 2 * min(x, y) > count,
        "H": 3 * min(a, b) >= 2 * count,
        "E": s > 0,
    }


def releases(windows, clock, book, ids):
    data, cal = book
    stage, seq, prior = data
    panel = prior["simple" if windows is prior["current"] else "joint"]
    base = {w["origin"]: w["cities"] for w in panel}
    earlier = {w["origin"]: w for w in seq["initial"]}
    for w, old, now in switches(windows, data, ids):
        t = w["origin"]
        info = {}
        if stage == "revision":
            before = snapshot(cal, earlier[t], ids)
            after = snapshot(cal, clock[t], ids)
            for k, s in now.items():
                if s * old[k] != -1:
                    continue
                votes = ballot(before, after, k, s)
                if votes:
                    info[k] = (s, base[t][k]["forecast_pct"]["N"], votes)
        yield w, info


def replay(windows, clock, book, ids, train):
    rows = []
    for w, info in releases(windows, clock, book, ids):
        cells = {}
        for k, c in w["cities"].items():
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            tag = None
            if k in info:
                s, prior, votes = info[k]
                for a, keep_update in protect(votes, s).items():
                    if not keep_update:
                        p[a] = prior
                count, x, y, _, _ = votes
                tag = f"{int(2 * x > count)}{int(2 * y > count)}"
            cells[k] = {**project(c, p), "tag": tag}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def band(c):
    y = c["observed_pct"]
    return "rise" if y >= 1 else "fall" if y <= -1 else "small"


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            tag = c.get("tag")
            if not tag:
                continue
            s = c["forecast_sign"]["N"]
            group = band(c)
            for name in ("all", tag, tag + "_" + str(s), group, group + "_" + tag):
                by[name].append(c)
            events.append([t, k, s, tag, group])
    return {
        "events": events,
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    for name, g in stats.items():
        scores = g["all"]["scores"]
        checks[name + "_vs_D"] = (
            scores["B"]["hits"] > scores["D"]["hits"]
            and scores["B"]["mae_pp"] <= scores["D"]["mae_pp"]
        )
    for period in ("all", "recent"):
        slices = stats["joint"][period]["audit"]["slices"]
        for side in ("rise", "fall"):
            stats_side = slices.get(side)
            checks[period + "_" + side] = bool(
                stats_side
                and stats_side["B"]["net"] >= 0
                and (side == "fall" or stats_side["B"]["net"] > stats_side["D"]["net"])
            )
    return {}
