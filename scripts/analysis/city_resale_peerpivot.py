"""Check whether disproportionately early peer turns precede a local reversal."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from math import comb, prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_peerbond as prior
from . import city_resale_pricequantile as base
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices


def quarter(seq):
    return direction(prod(seq) - 10**9)


def evidence(cal, ref, m, issued):
    months = [add_months(m, i) for i in range(-41, -5)]
    if months[0] < max(min(cal), min(ref)):
        return {}
    local, other = (prior.history(book, months, issued) for book in (cal, ref))
    if local.keys() & other.keys():
        raise ValueError("overlapping validation panels")
    votes = {}
    for k in other:
        seq = prices(ref, m, k, 6, issued)
        votes[k] = (quarter(seq[:3]), quarter(seq[3:]), direction(seq[-1] - 1000))
    return {k: (*prior.groups(v, other), votes) for k, v in local.items()}


def threshold(size, n, total):
    return max(2, 1 + size * total // n)


def chance(size, n, total):
    return Fraction(
        sum(
            comb(total, i) * comb(n - total, size - i)
            for i in range(threshold(size, n, total), size + 1)
        ),
        comb(n, size),
    )


def decide(f, ticks, link):
    a = f["A"]
    side = direction(a)
    out = dict.fromkeys(prior.Study.ARMS, a)
    out.update(N=f["N"], D=f["D"])
    if not side or not link:
        return out, None
    near, far, votes = link
    own, new = (side * (tick - 1000) for tick in ticks)
    crossing = {k for k, (x, y, _) in votes.items() if x == side == -y}
    latest = {k for k, (_, y, z) in votes.items() if y == z == -side}
    both = crossing & latest
    n = len(votes)

    def supports(peers, voters):
        return len(voters.intersection(peers)) >= threshold(len(peers), n, len(voters))

    close = supports(near, both)
    count = len(both.intersection(near))
    rules = {
        "B": own > 0 and close,
        "C": own > 0 and supports(far, both),
        "Y": own > 0 and count >= 2,
        "P": own > 0 and supports(near, crossing),
        "H": own > 0 and supports(near, latest),
        "R": own < 0 and close,
        "L": close,
        "T": own > 0 and close and new < 0,
    }
    out.update({k: -a / 2 for k, on in rules.items() if on})
    return out, (
        near,
        count,
        far,
        len(both.intersection(far)),
        n,
        len(both),
    ) if own > 0 else None


class Study(prior.Study):
    def __init__(self, books):
        super().__init__(books)
        self.labels = {k: cal for cal in books for k in cal[min(cal)]["ticks"]}

    def replay(self, windows, clock, book, ids, train):
        rows = base.replay(windows, clock, book, ids, train)
        cal = book[1][0][0][0]
        ref = self.refs[id(cal)]
        for w in rows:
            info = clock[w["origin"]]
            m = date.fromisoformat(info["reference_month"] + "-01")
            issued = info["issued_on"]
            by_city = evidence(cal, ref, m, issued)
            for k, c in w["cities"].items():
                f, record = decide(c["forecast_pct"], c["ticks"], by_city.get(k))
                w["cities"][k] = {**project(c, f), "pivot": record, "issued": issued}
        return rows

    def audit(self, rows):
        out = flow.audit(rows)
        months, actions, ledger = [], [], []
        cities, years, monthly = Counter(), Counter(), Counter()
        paths = defaultdict(Counter)
        expected = matched = Fraction()
        delta = 0.0
        apart = 0
        for w in rows:
            t = w["origin"]
            risks = defaultdict(list)
            cells = w["cities"]
            head = next(iter(cells.values()))
            if "pivot" not in head:
                continue
            m = head["year_end"]
            months.append(m)
            end = add_months(date.fromisoformat(m + "-01"), 3)
            for k, c in cells.items():
                if not c["pivot"]:
                    continue
                near, count, far, distant, n, agree = c["pivot"]
                f = c["forecast_sign"]
                vote = -f["A"]
                gain = vote * c["observed_sign"]
                selected, remote = f["B"] == vote, f["C"] == vote
                expected += chance(len(near), n, agree) * gain
                tag = ("neither", "near", "far", "both")[selected + 2 * remote]
                short = quarter(prices(self.labels[k], end, k, 3)) * vote
                paths[tag].update(
                    n=1,
                    net=gain,
                    gained=int(gain > 0),
                    lost=int(gain < 0),
                    early=int(short > 0),
                    sustained=int(short > 0 and gain > 0),
                )
                risks[vote].append((selected, gain))
                if not selected and not remote:
                    continue
                ledger.append(
                    [t, k, vote, gain, near, count, far, distant, n, agree, short]
                )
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
                num = sum(on for on, _ in seq)
                matched += Fraction(num * sum(y for _, y in seq), len(seq))
        out["bond"] = {
            "months": months,
            "actions": actions,
            "ledger": ledger,
            "paths": paths,
            "cities": cities,
            "years": years,
            "monthly": monthly,
            "random_peers": float(expected),
            "random_cities": float(matched),
            "apart": apart,
            "apart_loss_sum": delta,
        }
        return out

    @staticmethod
    def extra_checks(stats, transfer, checks):
        prior.Study.extra_checks(stats, transfer, checks)
        for name, g in (("joint", stats["joint"]), ("market16", transfer["market16"])):
            years = g["all"]["audit"]["bond"]["years"]
            checks[name + "_omit_2021"] = (
                sum(v for y, v in years.items() if y != "2021") > 0
            )
        return {}
