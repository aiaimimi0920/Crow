"""Use an independent market only to qualify amplitude increases."""

from collections import defaultdict
from datetime import date
from statistics import mean

from . import city_resale_unionrange as prior
from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

ARMS = prior.ARMS
PAIRS = prior.PAIRS


def votes(peers, info, ids):
    m = date.fromisoformat(info["reference_month"] + "-01")
    keys = peers[m]["ticks"].keys()
    if keys & ids.keys() or (len(ids), len(keys)) not in ((52, 16), (16, 52)):
        raise ValueError("unmatched external market")
    series = [prices(peers, m, k, 3, info["issued_on"]) for k in keys]
    return tuple(mean(certain(v[-n:]) for v in series) for n in (1, 3))


def apply(a, c, ballot):
    if direction(c) != direction(a):
        raise ValueError("direction changed during calibration")
    p = dict.fromkeys(ARMS, c)
    p["A"] = a
    if abs(c) <= abs(a):
        return p, None
    m, q = [max(0, direction(a) * v) for v in ballot]
    p.update(
        B=a + min(m, q) * (c - a),
        P=a + m * (c - a),
        Y=a + q * (c - a),
        H=c if m and q else a,
        R=a,
    )
    return p, f"{int(m > 0)}{int(q > 0)}"


def replay(windows, clock, book, ids, train):
    data, (base, peers) = book
    out = []
    for w in prior.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        ballot = votes(peers, clock[t], ids)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p, tag = apply(f["A"], f["B"], ballot)
            p.update(N=f["N"], D=f["D"])
            cells[k] = {**project(c, p), "expansion": tag}
        out.append({"origin": t, "cities": cells})
    return out


def expansion(rows):
    by = defaultdict(lambda: defaultdict(list))
    for w in rows:
        for c in w["cities"].values():
            if tag := c.get("expansion"):
                by[tag][w["origin"]].append(c)
    result = {}
    for tag, months in by.items():
        cells = [c for values in months.values() for c in values]

        def gain(c):
            return -c["forecast_sign"]["A"] * c["observed_sign"]

        result[tag] = {
            "hits": sum(hit(c, "A") for c in cells),
            "flip_net": sum(map(gain, cells)),
            "full": paired(cells, "C", "A"),
            "limited": paired(cells, "B", "A"),
            "months": len(months),
            "month_flip": mean(mean(map(gain, v)) for v in months.values()),
            "month_mae": mean(
                paired(v, "C", "A")["mae_delta_pp"] for v in months.values()
            ),
        }
    return result


def audit(rows):
    wrong = [c for w in rows for c in w["cities"].values() if not hit(c, "A")]
    return {
        **prior.audit(rows),
        "expansion": expansion(rows),
        "wrong_vs_full": paired(wrong, "B", "C"),
    }


def extra_checks(stats, transfer, checks):
    prior.extra_checks(stats, transfer, checks)
    for name, g in (stats | transfer).items():
        checks[name + "_vs_full"] = all(
            g[period]["pairs"]["B-C"]["mae_delta_pp"] < 0
            for period in ("all", "recent")
        )
    checks["wrong_reduced"] = (
        stats["joint"]["all"]["audit"]["wrong_vs_full"]["mae_delta_pp"] < 0
    )
    return {}
