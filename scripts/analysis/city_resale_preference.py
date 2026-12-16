"""Study whether preferences beyond explicit homebuying plans anticipate price recoveries."""

from collections import defaultdict
from datetime import date

from . import city_resale_recovery as recovery
from . import city_resale_rolloff as trend
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_resale_centres import ROSTER
from .city_resale_intent import lag, previous
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

ARMS = "NBDRCVEPAJ"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def delta(surveys, t, at):
    q = previous(t)
    a, b = surveys.get(q), surveys.get(lag(q, 4))
    if not a or not b or max(a["visible"], b["visible"]) >= at:
        return None
    diff = [a[k] - b[k] for k in ("saving", "investment", "consumption", "net")]
    return [q, *diff, a["net"]]


def rules(signal, member):
    _, s, i, c, n, level = signal
    invest = s < -1 and i > 1
    return {
        "B": member and invest and n > 2,
        "C": member and s < -1 and c > 1 and n > 2,
        "V": member and invest,
        "E": member and n > 2,
        "P": member and invest and level > 1,
        "A": invest and n > 2,
    }


def replay(windows, clock, book, ids, train):
    _, (pair, surveys, _) = book
    out = []
    for w in recovery.replay(windows, clock, book, ids, train):
        t = w["origin"]
        info = clock[t]
        at = info["issued_on"]
        signal = delta(surveys, t, at)
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["D"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"], R=f["B"])
            eligible = bool(
                signal
                and c["forecast_sign"]["D"] < 0
                and certain(prices(pair[0], m, k, 3, at)) < 0
            )
            if eligible:
                flags = rules(signal, k in ROSTER)
                p.update({a: -d / 2 for a, yes in flags.items() if yes})
            p["J"] = max(p["R"], p["B"])
            cells[k] = {**project(c, p), "signal": signal, "eligible": eligible}
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    timeline = {}
    events = []
    last = {}
    reports = defaultdict(list)
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for name in trend.periods(t):
            by[name].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            if not c["signal"]:
                continue
            timeline[t] = c["signal"]
            segment = "overlap" if c["poll"] else "added"
            by[segment].append(c)
            if not c["eligible"] or k not in ROSTER:
                continue
            by["eligible_" + segment].append(c)
            if c["observed_sign"] > 0:
                by["miss_" + segment].append(c)
            p = c["forecast_sign"]
            if p["B"] == p["D"]:
                continue
            q = c["signal"][0]
            reports[q].append(c)
            by["with_R" if p["R"] > 0 else "new"].append(c)
            events.append([t, k, q, c["observed_sign"], p["R"] > 0])
            if k not in last or i - last[k] >= 6:
                last[k] = i
                by["spaced"].append(c)
    impact = {q: paired(cs, "B", "D") for q, cs in reports.items()}
    return {
        "reports": impact,
        "events": events,
        "timeline": timeline,
        "drop_one": recovery.removal({q: v["net"] for q, v in impact.items()}),
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    g = stats["joint"]["all"]
    z = g["audit"]
    checks["drop_one"] = min(z["drop_one"].values(), default=0) > 0
    for name in ("spaced", "added", "new"):
        r = z["slices"].get(name)
        checks[name] = bool(r and r["B"]["net"] > r["D"]["net"])
    for a in "CVE":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for name, b in {**stats, **transfer}.items():
        checks[name + "_recent_vs_D"] = b["recent"]["pairs"]["B-D"]["net"] > 0
    return {}
