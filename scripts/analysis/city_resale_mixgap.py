"""Cross the two-panel downturn with the gap between sales mix and buyer funds."""

from . import city_resale_concord as prior
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_value import signals
from .run_city_buyer_funds import latest

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def decide(f, record):
    votes = signals(record)
    price = votes["V"] > 0
    funds = votes["D"] < 0
    joint = price and funds
    confirmed = f["B"] < 0
    return {
        "A": confirmed,
        "B": confirmed and joint,
        "C": confirmed and price,
        "Y": confirmed and funds,
        "P": joint,
        "H": f["F"] < 0 and joint,
        "R": f["G"] < 0 and joint,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, peers, records) = book
    out = []
    for w in prior.replay(windows, clock, (data, (pair, peers)), ids, train):
        t = w["origin"]
        record = latest(records, t, clock[t]["issued_on"])
        stamp = (
            [record["observation_month"], record["public_by_day"]] if record else None
        )
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["D"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            if c["forecast_sign"]["D"] > 0:
                flags = decide(f, record)
                p.update({a: -d / 2 for a, flag in flags.items() if flag})
            cells[k] = {**project(c, p), "stamp": stamp}
        out.append({"origin": t, "cities": cells})
    return out


def count(cs, arm):
    return sum(c["forecast_sign"][arm] != c["forecast_sign"]["D"] for c in cs)


def audit(rows):
    result = yearly.audit(rows)
    reports = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = list(w["cities"].values())

        reports.append(
            [t, cs[0]["year_end"], cs[0]["stamp"], count(cs, "A"), count(cs, "B")]
        )
    result["reports"] = reports
    return result


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        diff = a["pairs"]["B-A"]
        checks[name + "_vs_A"] = diff["net"] > 0 and diff["mae_delta_pp"] <= 0
        checks[name + "_both_sides"] = all(
            a["audit"]["slices"][tag]["B"]["net"]
            >= a["audit"]["slices"][tag]["D"]["net"]
            for tag in ("rise", "fall")
        )
    return {}
