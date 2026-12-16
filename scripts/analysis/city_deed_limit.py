"""Cross-group learning on strictly matured price disagreements; oracle kept separate."""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_pmi_once import prices

TRAIN = {"replication", "fresh", "wide"}
ARMS = "BXDYQSFH"


def states(cal: dict, m: date, city: str, at: str, major: int) -> tuple[bool, bool]:
    ticks = prices(cal, m, city, 3, at)
    annual = cal[m]["ticks"][city][1]
    worst = prod(2 * x - major for x in ticks)
    return (annual - 1000) * major > 0, (worst - 2000**3) * major > 0


def key(arm: str, major: int, flags: tuple) -> tuple:
    year, quarter = flags
    return arm, major, year if arm in "BY" else None, quarter if arm in "BQ" else None


def effect(n: float, c: dict) -> tuple[int, int, Fraction]:
    s = direction(n)
    truth = c["observed_sign"]
    net = int(-s == truth) - int(s == truth)
    value = Fraction(str(n))
    y = Fraction(str(c["observed_pct"]))
    return (
        net if truth == 1 else 0,
        net if truth == -1 else 0,
        abs(y + value / 2) - abs(y - value),
    )


@dataclass
class History:
    start: str = ""
    latest: str = ""
    last_ready: str = ""
    groups: set = field(default_factory=set)
    count: int = 0
    net: Fraction = Fraction()
    cost: Fraction = Fraction()

    def update(self, t: str, ready: str, donors: list) -> None:
        self.start = self.start or t
        self.latest = t
        self.last_ready = ready
        self.groups.update(d[0] for d in donors)
        self.count += 1
        self.net += Fraction(sum(up + down for _, (up, down, _) in donors), len(donors))
        self.cost += sum(cost for _, (_, _, cost) in donors) / len(donors)

    def accept(self) -> bool:
        return bool(
            self.start
            and str(add_months(date.fromisoformat(self.start), 6)) <= self.latest
            and self.net > 0
            and self.cost <= 0
        )

    def trace(self) -> dict:
        return {
            "first": self.start,
            "last": self.latest,
            "last_ready": self.last_ready,
            "groups": sorted(self.groups),
            "months": self.count,
            "accept": self.accept(),
            "net": float(self.net / self.count) if self.count else None,
            "mae_change": float(self.cost / self.count) if self.count else None,
        }


def settle(bank: dict, allowed: set, t: str, ready: str, cases: dict) -> None:
    buckets = defaultdict(list)
    for group, major, flags, c in cases.values():
        if group not in allowed:
            continue
        outcome = effect(c["forecast_pct"]["N"], c)
        for arm in "BDYQ":
            buckets[key(arm, major, flags)].append((group, outcome))
    for target, histories in bank.items():
        for k, items in buckets.items():
            donors = [d for d in items if d[0] != target]
            if donors:
                histories.setdefault(k, History()).update(t, ready, donors)


def calls(c: dict, fit: dict, flags: tuple) -> dict:
    n, x = c["forecast_pct"]["N"], c["forecast_pct"]["X"]
    p = {a: x if fit[a].accept() else n for a in "BDYQ"}
    p.update(
        N=n,
        U=c["forecast_pct"]["U"],
        X=x,
        S=x if all(flags) else n,
        F=-n / 2 if fit["B"].accept() else n,
        H=n / 2 if p["B"] != n else n,
    )
    return p


def replay(
    rows: list, schedule: dict, groups: dict, cal: dict, allowed: set
) -> tuple[list, list]:
    bank = {g: {} for g in set(groups.values())}
    pending = deque()
    out = []
    log = []
    last = None
    for row in rows:
        t = row["origin"]
        w = schedule[t]
        at = w["issued_on"]
        if (
            (last and add_months(last, 1) != date.fromisoformat(t))
            or not t <= at < w["label_ready"]
            or (pending and pending[-1][1] >= w["label_ready"])
        ):
            raise ValueError("unexpected label schedule")
        last = date.fromisoformat(t)
        while pending and pending[0][1] < at:
            settle(bank, allowed, *pending.popleft())
        m = date.fromisoformat(w["reference_month"] + "-01")
        cells = row["cities"]
        total = Counter()
        for k, c in cells.items():
            total[groups[k]] += c["forecast_sign"]["N"]
        balance = sum(total.values())
        cases = {}
        batch = {}
        for city, c in cells.items():
            g = groups[city]
            major = direction(balance - total[g])
            f = c["forecast_sign"]
            n = c["forecast_pct"]["N"]
            if f["N"] * major < 0:
                flags = states(cal, m, city, at, major)
                cases[city] = (g, major, flags, c)
                fit = {a: bank[g].get(key(a, major, flags), History()) for a in "BDYQ"}
                p = calls(c, fit, flags)
                if f["X"] != f["N"]:
                    log.append(
                        {
                            "origin": t,
                            "issued_on": at,
                            "city": city,
                            "group": g,
                            "major": major,
                            "flags": flags,
                            "history": {a: h.trace() for a, h in fit.items()},
                            "forecast_pct": p,
                        }
                    )
            else:
                if f["X"] != f["N"]:
                    raise ValueError("overriding a non-dissent")
                p = {**dict.fromkeys(ARMS + "N", n), "U": c["forecast_pct"]["U"]}
            batch[city] = {
                **c,
                "forecast_pct": p,
                "forecast_sign": {a: direction(q) for a, q in p.items()},
            }
        pending.append((t, w["label_ready"], cases))
        out.append({"origin": t, "cities": batch})
    return out, log


def frontier(rows: list, log: list) -> dict:
    """Only post-scoring: group one indivisible adoption decision at a time."""
    lookup = {w["origin"]: w["cities"] for w in rows}
    answers = {}
    for mode in ("month", "state", "row"):
        units = defaultdict(list)
        for e in log:
            t, k = e["origin"], e["city"]
            c = lookup[t][k]
            unit = (
                t
                if mode == "month"
                else (t, tuple(e["flags"]))
                if mode == "state"
                else (t, k)
            )
            units[unit].append(effect(c["forecast_pct"]["N"], c))
        best = {(0, 0): Fraction()}
        for outcomes in units.values():
            du, dd, cost = map(sum, zip(*outcomes, strict=True))
            for (u, d), loss in list(best.items()):
                point = u + du, d + dd
                if point not in best or loss + cost < best[point]:
                    best[point] = loss + cost
        valid = {(u, d): loss for (u, d), loss in best.items() if u >= 0 and d >= 0}
        summary = {"units": len(units)}
        for rule in ("recall_only", "with_mae"):
            options = [
                (u, d) for (u, d), v in valid.items() if rule == "recall_only" or v <= 0
            ]
            maxup = max(u for u, d in options)
            total = max(u + d for u, d in options)
            summary[rule] = {
                "max_up": maxup,
                "max_net": total,
                "max_net_split": sorted([u, d] for u, d in options if u + d == total),
            }
        answers[mode] = summary
    return answers
