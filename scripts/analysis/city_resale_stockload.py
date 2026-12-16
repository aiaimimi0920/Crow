"""Distinguish a failed price bounce from a falling path after an upward revision."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_fundnews as news
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .run_city_buyer_funds import latest


def increasing(now, old):
    """Compare two half-unit rectangles by exact cross multiplication."""
    if not now or not old:
        return None
    stock, sales = now
    prev, sold = old
    low = (2 * stock - 1) * (2 * sold - 1) > (2 * prev + 1) * (2 * sales + 1)
    high = (2 * stock + 1) * (2 * sold + 1) < (2 * prev - 1) * (2 * sales - 1)
    return int(low) - int(high)


def pressure(records, index, info):
    row = latest(records, info["origin"], info["issued_on"])
    if not row:
        return None, None, None, None, False
    m = row["observation_month"]
    old = [str(add_months(date.fromisoformat(m + "-01"), -j))[:7] for j in (12, 24)]

    def level(month):
        r = index.get(month)
        if r and r[0] < info["issued_on"]:
            return r[1]
        return None

    one, two = (increasing(level(m), level(k)) for k in old)
    comparable = None
    if level(m):
        diff = row["unsold_yoy_tenths"] - row["residential_yoy_tenths"]
        comparable = int(diff > 1) - int(diff < -1)
    stable = not any(old[1] < cut <= m for cut in ("2023-04", "2024-02"))
    return m, one, two, comparable, stable


def decide(f, first, signal):
    _, one, two, comparable, stable = signal
    a = f["A"]
    result = dict.fromkeys(Study.ARMS, a)
    result.update(N=f["N"], D=f["D"], C=f["B"])
    if direction(first) != -1 or direction(a) != 1:
        return result
    both = two == comparable == 1
    flags = {
        "B": both,
        "Y": two == 1,
        "P": comparable == 1,
        "H": one == 1,
        "R": one == two == 1,
        "L": both and stable,
    }
    value = -min(abs(a), abs(first))
    result.update({k: value for k, yes in flags.items() if yes})
    return result


def outcome(ticks):
    """Outcome only: t, then t+1..6. The bridge t is never part of the target."""
    if len(ticks) != 7:
        raise ValueError("incomplete evaluation path")
    seq = ticks[1:]
    early = [prod(seq[:i]) - 1000**i for i in range(1, 4)]
    late = prod(seq[3:]) - 1000**3
    total = prod(seq) - 1000**6
    return {
        "bridge_up": int(ticks[0] > 1000),
        "first_up": int(early[-1] > 0),
        "last_up": int(late > 0),
        "first_peak": int(max(early) > 0),
        "truth": direction(total / 10**16),
        "change": total / 10**16,
    }


def diagnose(rows, cal):
    for w in rows:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k, c in w["cities"].items():
            if "upturn" not in c:
                continue
            path = outcome(prices(cal, add_months(t, 6), k, 7))
            if (
                abs(path["change"] - c["observed_pct"]) > 1e-7
                or path["truth"] != c["observed_sign"]
            ):
                raise ValueError("different six-month target")
            c["outcome"] = path


def audit(rows):
    out = flow.audit(rows)
    groups = defaultdict(Counter)
    months = {}
    events = []
    gains = Counter()
    for w in rows:
        t = w["origin"]
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "load" not in head:
            continue
        months[t] = head["load"]
        for k, c in cells.items():
            if "upturn" not in c:
                continue
            local, base = c["upturn"]
            path = c["outcome"]
            f = c["forecast_sign"]
            y = path["truth"]
            tags = [
                "all",
                "local_up" if local else "no_local_up",
                "u_turn" if base else "not_u_turn",
                t[:4],
            ]
            if y <= 0:
                tags.append("miss")
                tags.append(
                    "faded"
                    if path["first_up"]
                    else "brief"
                    if path["first_peak"]
                    else "never"
                )
            if c["load"][2] is not None:
                tags.append("available")
            if f["B"] != f["A"]:
                tags.append("action")
                gains[t] -= y
            for tag in tags:
                groups[tag].update(
                    n=1,
                    correct=int(y > 0),
                    down=int(y < 0),
                    large_down=int(path["change"] <= -1),
                    net=-y if f["B"] != f["A"] else 0,
                    **{
                        j: path[j]
                        for j in ("bridge_up", "first_up", "last_up", "first_peak")
                    },
                )
            events.append([t, k, local, base, path, f["B"]])
    out["rebound"] = {
        "groups": dict(groups),
        "signals": months,
        "events": events,
        "drop_month": sum(gains.values()) - max([0, *gains.values()]),
    }
    return out


class Study(news.Study):
    ARMS = news.ARMS + "L"
    PAIRS = (*news.PAIRS, "L-N", "B-L")
    audit = staticmethod(audit)

    def __init__(self, index):
        super().__init__()
        self.index = index
        self.local = {}

    def replay(self, windows, clock, book, ids, train):
        (stage, _, panels), (((pair, records), _), _, _) = book
        key = (windows is panels["current"], tuple(sorted(ids)))
        rows = super().replay(windows, clock, book, ids, train)
        for w in rows:
            t = w["origin"]
            signal = pressure(records, self.index, clock[t])
            for k, c in w["cities"].items():
                a = c["first_a"]
                f = c["forecast_pct"]
                if stage == "initial":
                    self.local[key, t, k] = direction(f["U"])
                p = decide(f, a, signal)
                cell = {**project(c, p), "load": signal}
                if direction(a) == -1 and direction(f["A"]) == 1:
                    local = c["ticks"][0] > 1000
                    base = self.local[key, t, k] < 0 and direction(f["U"]) == 1
                    cell["upturn"] = [local, base]
                w["cities"][k] = cell
        diagnose(rows, pair[0])
        return rows

    def extra_checks(self, stats, transfer, checks):
        if self.stage == "initial":
            return super().extra_checks(stats, transfer, checks)
        flow.extra_checks(stats, transfer, checks)
        for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
            z = g["all"]
            checks[name + "_without_month"] = z["audit"]["rebound"]["drop_month"] > 0
            checks[name + "_controls"] = (
                min(z["pairs"]["B-" + a]["net"] for a in "CYPHRL") > 0
            )
        return {}
