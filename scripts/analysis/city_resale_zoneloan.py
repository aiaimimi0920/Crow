"""Account for overlap between existing reversals, mortgage lag and regional protection."""

from collections import Counter, defaultdict

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_loanback import KNOWN, evidence
from .city_resale_zoneflow import area, votes
from .run_city_buyer_funds import latest

CONTROLS = "BCDLPQRVO"
PAIRS = (
    tuple("S-" + j for j in "XN" + CONTROLS)
    + tuple(j + "-X" for j in CONTROLS)
    + ("O-A", "A-N", "X-A")
)


def decide(first, a, x, rates, signal):
    f = dict.fromkeys("S" + CONTROLS, x)
    f["O"] = a
    if direction(first) != -1 or direction(a) != 1 or not rates:
        return f, None
    m, d, y = rates
    late = m + 1 < min(d, y)
    value = -min(abs(first), abs(a))
    if late:
        f["O"] = value
    if x != a:
        if direction(x) != -1:
            raise ValueError("unexpected X withdrawal")
        return f, "covered" if late else "other_X"
    if late:
        f["B"] = value
    if signal is None:
        return f, "missing" if late else "no_region"
    weak = signal["S"] != 1
    flags = {
        "S": late and weak,
        "C": late,
        "D": late and signal["S"] == -1,
        "L": weak,
        "P": weak and m + 1 < d,
        "Q": weak and m + 1 < y,
        "R": late and signal["U1"] != 1,
        "V": late and signal["V"] != 1,
    }
    f.update({j: value for j, v in flags.items() if v})
    return f, ("changed" if weak else "protected") if late else "not_late"


def replay(rows, series, early, update):
    out = []
    for row in rows:
        t = row["origin"]
        r = (
            latest(series, t, row["issued_on"])
            if update and t >= "2013-05-01"
            else None
        )
        rates = evidence(r)
        sales = r["sales"] if r else None
        cs = {}
        for k, c in row["cities"].items():
            f = c["forecast_pct"]
            zone = area(k, sales) if sales else None
            signal = votes(sales, zone) if zone else None
            points, tag = decide(early[t][k], f["A"], f["X"], rates, signal)
            cs[k] = {**project(c, {**f, **points}), "tag": tag, "zone": zone}
        out.append(
            {**row, "cities": cs, "report": r["observation_month"] if r else None}
        )
    return out


def audit(rows):
    by = defaultdict(Counter)
    tape = []
    seen = []
    cities = Counter()
    reports = Counter()
    outside = 0
    monthly = []
    for row in rows:
        t = row["origin"]
        m = row["report"]
        net = 0
        for k, c in row["cities"].items():
            if not c["tag"]:
                continue
            gain = -c["observed_sign"]
            tag = c["tag"]
            by[tag].update(n=1, net=gain, saved=int(gain > 0), lost=int(gain < 0))
            seen.append([t, k, m, c["zone"], tag, gain])
            if tag == "changed":
                tape.append([row["issued_on"], m, k, t, gain, c["zone"]])
                cities[k] += gain
                reports[m] += gain
                net += gain
                if t[:4] not in KNOWN:
                    outside += gain
        monthly.append(net)
    total = sum(monthly)
    return {
        "by": dict(by),
        "events": seen,
        "ledger": tape,
        "reports": dict(reports),
        "stress": {
            "outside_known": outside,
            "drop_city": total - max([0, *cities.values()]),
            "drop_report": total - max([0, *reports.values()]),
            "drop12": total
            - max([0] + [sum(monthly[i : i + 12]) for i in range(len(monthly) - 11)]),
        },
    }


def evaluate(rows, prior, loan):
    out = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][j] != prior[tag]["scores"][j] for j in "NAX"):
            raise ValueError("unmatched parent scores")
        if z["scores"]["O"] != loan[tag]["scores"]["B"]:
            raise ValueError("different loanback scores")
        out[tag] = {**z, "audit": audit(seq)}
    return out


def accepted(results):
    for tag in ("all", "recent"):
        for key in ("S-X", "S-N"):
            p = results[tag]["pairs"][key]
            if p["net"] <= 0 or p["mae_delta_pp"] > 1e-10:
                return False
    full = results["all"]
    return (
        min(full["pairs"]["S-" + k]["net"] for k in CONTROLS) > 0
        and min(full["audit"]["stress"].values()) > 0
        and results["unique"]["net"] > 0
        and min(v["S-X"]["hit_delta_pp"][0] for v in full["intervals"].values()) > 0
    )
