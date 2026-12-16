"""Cross-cohort failure of the first three observable months of a previous call."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_resale_relay import trend

CONTROLS = "LGMD"
PAIRS = (
    tuple("S-" + k for k in "XN" + CONTROLS)
    + tuple(k + "-X" for k in CONTROLS)
    + ("X-N", "A-N")
)


def evidence(ids, old, current, moves, group, side):
    peers = [k for k, g in ids.items() if g != group]
    cohort = [k for k in peers if old[k] == side]
    return (
        len(cohort),
        sum(moves[k] == -side for k in cohort),
        sum(current[k] == -side for k in cohort),
        len(peers),
        sum(moves[k] == -side for k in peers),
    )


def choose(x, signal):
    f = dict.fromkeys("S" + CONTROLS, x)
    if signal is None:
        return f
    local, n, breaks, changes, total, market = signal
    group = n >= 3 and 2 * breaks > n
    active = {
        "S": local and group,
        "L": local,
        "G": group,
        "M": local and 2 * market > total,
        "D": local and group and 2 * changes > n,
    }
    for key, yes in active.items():
        if yes:
            f[key] = -x / 2
    return f


def attach(c, signal):
    f = c["forecast_pct"]
    return {**project(c, {**f, **choose(f["X"], signal)}), "breach": signal}


def replay(rows, book, ids):
    old = {}
    out = []
    for row in rows:
        t = row["origin"][:7]
        m = date.fromisoformat(row["reference_month"] + "-01")
        start = str(add_months(m, -3))[:7]
        if t in old or row["cities"].keys() != ids.keys():
            raise ValueError("unmatched cohort or duplicate month")
        current = {k: c["forecast_sign"]["A"] for k, c in row["cities"].items()}
        signals = {}
        if start in old:
            issued, votes = old[start]
            if issued >= row["issued_on"]:
                raise ValueError("unavailable previous call")
            moves = {k: trend(prices(book, m, k, 3, row["issued_on"])) for k in ids}
            cache = {}
            for k, c in row["cities"].items():
                s = current[k]
                if not s or votes[k] != s or c["forecast_sign"]["X"] != s:
                    continue
                key = (ids[k], s)
                if key not in cache:
                    cache[key] = evidence(ids, votes, current, moves, *key)
                signals[k] = (moves[k] == -s, *cache[key])
        elif old and start >= min(old):
            raise ValueError("missing prior call")
        old[t] = (row["issued_on"], current)
        cs = {k: attach(c, signals.get(k)) for k, c in row["cities"].items()}
        out.append({**row, "cities": cs})
    return out


def subset(rows, index):
    out = []
    for row in rows:
        t = row["origin"]
        if t not in index and t >= min(index):
            raise ValueError("incomplete common panel")
        cs = {
            k: index[t][k] if t in index else attach(c, None)
            for k, c in row["cities"].items()
        }
        out.append({**row, "cities": cs})
    return out


def audit(rows):
    groups = defaultdict(Counter)
    cities = Counter()
    years = Counter()
    series = []
    tape = []
    records = []
    for row in rows:
        m = row["reference_month"]
        value = 0
        for k, c in row["cities"].items():
            sig = c["breach"]
            if sig is None:
                continue
            local, n, broken, changed, _, _ = sig
            f = c["forecast_sign"]
            gain = -f["X"] * c["observed_sign"]
            code = (
                "small"
                if n < 3
                else "held"
                if 2 * broken <= n
                else "switched"
                if 2 * changed > n
                else "broken"
            )
            for key in (f"{int(local)}/{code}", f"{int(local)}/{code}/{f['X']}"):
                groups[key]["n"] += 1
                groups[key]["opposite"] += int(gain == 1)
                groups[key]["same"] += int(gain == -1)
            acts = "".join(j for j in "S" + CONTROLS if f[j] != f["X"])
            records.append([row["origin"], k, sig, acts])
            if "S" in acts:
                tape.append([row["issued_on"], m, k, row["origin"], gain, f["X"]])
                years[m[:4]] += gain
                cities[k] += gain
                value += gain
        series.append(value)
    net = sum(series)
    return {
        "ledger": tape,
        "evidence": records,
        "groups": dict(groups),
        "years": dict(years),
        "stress": {
            "outside": net - years["2023"],
            "drop_year": net - max([0, *years.values()]),
            "drop_city": net - max([0, *cities.values()]),
            "drop12": net
            - max([0] + [sum(series[i : i + 12]) for i in range(len(series) - 11)]),
        },
    }


def evaluate(rows, prior):
    out = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][j] != prior[tag]["scores"][j] for j in "NAX"):
            raise ValueError("unmatched parent scores")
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
