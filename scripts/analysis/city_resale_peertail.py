"""Assess peer reversal concentration against the exact conditional tail."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from functools import lru_cache
from itertools import product
from math import comb

from . import city_resale_flowkernel as flow
from . import city_resale_peerbond as bond
from . import city_resale_peerpivot as prior
from . import city_resale_pricequantile as base
from .city_direction import direction
from .city_fold_harness import project

LIMIT = Fraction(1, 20)


@lru_cache(maxsize=4096)
def tail(n, total, size, count):
    mass = sum(
        comb(total, i) * comb(n - total, size - i)
        for i in range(count, min(total, size) + 1)
    )
    return Fraction(mass, comb(n, size))


@lru_cache(maxsize=1024)
def alarm_probability(n, total, size):
    for i in range(1, min(size, total) + 1):
        p = tail(n, total, size, i)
        if p <= LIMIT:
            return p
    return Fraction()


def decide(f, ticks, link):
    old, _ = prior.decide(f, ticks, link)
    a = f["A"]
    side = direction(a)
    if not side or not link:
        return old, None
    near, far, votes = link
    own, new = (side * (v - 1000) for v in ticks)
    crossing = {k for k, (x, y, _) in votes.items() if x == side == -y}
    latest = {k for k, (_, y, z) in votes.items() if y == z == -side}
    both = crossing & latest
    n = len(votes)

    def score(peers, voters):
        return tail(n, len(voters), len(peers), len(voters.intersection(peers)))

    close, remote = score(near, both), score(far, both)
    alarm = close <= LIMIT
    rules = {
        "B": own > 0 and alarm,
        "Y": own > 0 and remote <= LIMIT,
        "P": own > 0 and score(near, crossing) <= LIMIT,
        "H": own > 0 and score(near, latest) <= LIMIT,
        "R": own < 0 and alarm,
        "L": alarm,
        "T": own > 0 and alarm and new < 0,
    }
    out = {**old, "C": old["B"]}
    out.update({k: -a / 2 if yes else a for k, yes in rules.items()})
    if own <= 0:
        return out, None
    return out, (close, remote, alarm_probability(n, len(both), len(near)))


def contrast(risks):
    result = Counter()
    for seq in risks.values():
        flipped = [row for row in seq if row[1] > 0]
        stayed = [row for row in seq if row[1] < 0]
        for (_, _, x, near, far), (_, _, y, other, distant) in product(flipped, stayed):
            for name, a, b in (("near", near, other), ("far", far, distant)):
                value = int(a < b) - int(a > b)
                for tag in ("all", "one") if abs(x - y) <= 1 else ("all",):
                    result[name, tag, value] += 1
    return result


def ranking(months, name, tag):
    scores = []
    counts = Counter()
    for row in months:
        wins, ties, losses = (row[name, tag, q] for q in (1, 0, -1))
        if wins + ties + losses:
            scores.append(Fraction(2 * wins + ties, 2 * (wins + ties + losses)))
            counts.update(wins=wins, ties=ties, losses=losses)
    return {
        "origins": len(scores),
        "counts": counts,
        "pair": (counts["wins"] + counts["ties"] / 2) / sum(counts.values())
        if scores
        else None,
        "month": float(sum(scores) / len(scores)) if scores else None,
    }


def audit(rows):
    out = flow.audit(rows)
    months, actions, contrasts = [], [], []
    cities, years, monthly = Counter(), Counter(), Counter()
    expected = matched = Fraction()
    delta = 0.0
    apart = 0
    for w in rows:
        t = w["origin"]
        risks = defaultdict(list)
        cells = w["cities"]
        head = next(iter(cells.values()))
        if "tails" not in head:
            continue
        m = head["year_end"]
        months.append(m)
        for k, c in cells.items():
            if not c["tails"]:
                continue
            near, far, prob = c["tails"]
            f = c["forecast_sign"]
            vote = -f["A"]
            gain = vote * c["observed_sign"]
            selected = f["B"] == vote
            expected += prob * gain
            risks[vote].append((selected, gain, c["ticks"][0], near, far))
            if not selected:
                continue
            actions.append([c["issued"], k, m, t, gain, vote])
            cities[k] += gain
            years[t[:4]] += gain
            monthly[t] += gain
            if not "2020-12" <= t[:7] <= "2021-11":
                y = c["observed_pct"]
                p = c["forecast_pct"]
                delta += abs(p["B"] - y) - abs(p["A"] - y)
                apart += gain
        for seq in risks.values():
            matched += Fraction(
                sum(x[0] for x in seq) * sum(x[1] for x in seq), len(seq)
            )
        contrasts.append(contrast(risks))
    out["bond"] = {
        "months": months,
        "actions": actions,
        "cities": cities,
        "years": years,
        "monthly": monthly,
        "random_peers": float(expected),
        "random_cities": float(matched),
        "apart": apart,
        "apart_loss_sum": delta,
        "ranking": {
            tag: {name: ranking(contrasts, name, tag) for name in ("near", "far")}
            for tag in ("all", "one")
        },
    }
    return out


class Study(bond.Study):
    audit = staticmethod(audit)

    def replay(self, windows, clock, book, ids, train):
        rows = base.replay(windows, clock, book, ids, train)
        cal = book[1][0][0][0]
        ref = self.refs[id(cal)]
        for w in rows:
            info = clock[w["origin"]]
            m = date.fromisoformat(info["reference_month"] + "-01")
            issued = info["issued_on"]
            by_city = prior.evidence(cal, ref, m, issued)
            for k, c in w["cities"].items():
                f, record = decide(c["forecast_pct"], c["ticks"], by_city.get(k))
                w["cities"][k] = {**project(c, f), "tails": record, "issued": issued}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        prior.Study.extra_checks(stats, transfer, checks)
        for name, g in (("joint", stats["joint"]), ("market16", transfer["market16"])):
            for period in ("all", "recent"):
                score = g[period]["audit"]["bond"]["ranking"]["one"]
                a, b = score["near"]["month"], score["far"]["month"]
                checks[name + "_rank_" + period] = (
                    a is not None and b is not None and a > max(0.5, b)
                )
        return {}
