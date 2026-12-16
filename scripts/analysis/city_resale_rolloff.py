"""Separate changes in the commercial price trend from its existing direction."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band, releases
from .city_resale_ceiling import extra_checks as standard_checks
from .city_resale_era import robust
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

ARMS = "NBDPALC"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def poll(new, old, now, keys):
    m = date.fromisoformat(old["reference_month"] + "-01")
    latest = add_months(m, 1)
    if (
        str(latest)[:7] != now["reference_month"]
        or old["origin"] != now["origin"]
        or old["issued_on"] >= now["issued_on"]
    ):
        raise ValueError("inconsistent issue clocks")
    result = {}
    for k in keys:
        earlier = prices(new, m, k, 3, old["issued_on"])
        (incoming,) = prices(new, latest, k, 1, now["issued_on"])
        delta = incoming - earlier[0]
        result[k] = (certain(earlier), int(delta > 1) - int(delta < -1))
    return result


def decide(votes, k, s):
    previous, own = votes[k]
    peers = [s * v for j, (_, v) in votes.items() if j != k]
    aligned = previous == s
    weak = robust(peers)
    return {
        "B": aligned and weak,
        "D": True,
        "P": aligned,
        "A": weak,
        "L": aligned and own * s <= 0,
        "C": aligned and not weak,
    }, [s, aligned, s * own, sum(peers), min(peers)]


def replay(windows, clock, book, ids, train):
    data, (resale, new) = book
    old = {w["origin"]: w for w in data[1]["initial"]}
    rows = []
    for w, info in releases(windows, clock, (data, resale), ids):
        t = w["origin"]
        votes = poll(new, old[t], clock[t], ids) if info else {}
        cells = {}
        for k, c in w["cities"].items():
            p = dict.fromkeys(ARMS, c["forecast_pct"]["N"])
            record = None
            if k in info:
                s, prior, _ = info[k]
                hold, record = decide(votes, k, s)
                p.update({a: prior for a, yes in hold.items() if yes})
            cells[k] = {**project(c, p), "roll": record}
        rows.append({"origin": t, "cities": cells})
    return rows


def periods(t):
    m = date.fromisoformat(t)
    i = (m.year - 2013) * 12 + m.month - 5
    if not 0 <= i < 156:
        raise ValueError("outside common period")
    yield "quarter_" + str(i // 39 + 1)
    if m.year != 2014:
        yield "without_2014"
        if m.year != 2021:
            yield "without_both"
    yield "wave" if t[:7] in ("2014-05", "2014-06") else "outside_wave"


def audit(rows):
    by = defaultdict(list)
    events = []
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        for name in periods(t):
            by[name].extend(w["cities"].values())
        for k, c in w["cities"].items():
            detail = c.get("roll")
            if detail:
                events.append([t, k, *detail])
                for name in ("all", band(c)):
                    by[name].append(c)
    return {
        "events": events,
        "slices": {
            key: {a: paired(cs, a, "N") for a in ARMS[1:]} for key, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    standard_checks(stats, transfer, checks)
    slices = stats["joint"]["all"]["audit"]["slices"]
    checks["four_periods"] = all(
        slices[f"quarter_{i}"]["B"]["net"] >= 0 for i in range(1, 5)
    )
    checks["without_both"] = slices["without_both"]["B"]["net"] > 0
    return {}
