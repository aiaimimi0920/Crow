"""Find cities with a shared relative price cycle before the current quarter."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from math import comb, prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_flowkernel as flow
from . import city_resale_pricequantile as base
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_billturn import Study as Arms
from .city_resale_fundlag import unique_actions


def ranks(ticks):
    counts = Counter(v[0] for v in ticks.values())
    below = 0
    values = {}
    for tick, n in sorted(counts.items()):
        values[tick] = 2 * below + n - len(ticks)
        below += n
    return {k: values[v[0]] for k, v in ticks.items()}


def history(cal, months, issued):
    columns = defaultdict(list)
    for m in months:
        if cal[m]["public_by_day"] > issued:
            raise ValueError("unpublished peer history")
        for k, v in ranks(cal[m]["ticks"]).items():
            columns[k].append(v)
    return columns


def groups(local, others):
    def score(other):
        return len(local) * sum(a * b for a, b in zip(local, other, strict=True)) - sum(
            local
        ) * sum(other)

    values = {k: score(other) for k, other in others.items()}
    ordered = sorted(values.values())
    size = len(others) // 4
    return (
        [k for k, v in values.items() if v >= ordered[-size]],
        [k for k, v in values.items() if v <= ordered[size - 1]],
    )


def links(cal, ref, m, issued):
    months = [add_months(m, i) for i in range(-38, -2)]
    if months[0] < max(min(cal), min(ref)):
        return {}
    local, other = (history(book, months, issued) for book in (cal, ref))
    if local.keys() & other.keys():
        raise ValueError("overlapping peer panels")
    votes = {}
    for k in other:
        seq = prices(ref, m, k, 3, issued)
        votes[k] = (direction(seq[-1] - 1000), direction(prod(seq) - 10**9))
    return {k: (*groups(v, other), votes) for k, v in local.items()}


def chance(n, agree, size):
    good = sum(
        comb(agree, j) * comb(n - agree, size - j)
        for j in range(size // 2 + 1, size + 1)
    )
    return Fraction(good, comb(n, size))


def decide(f, ticks, link):
    a = f["A"]
    p = dict.fromkeys(Arms.ARMS, a)
    p.update(D=f["D"], N=f["N"])
    side = direction(a)
    if not side or not link:
        return p, None
    near, far, votes = link
    own, new = (side * (v - 1000) < 0 for v in ticks)
    agree = {k for k, v in votes.items() if v == (-side, -side)}
    count = len(agree.intersection(near))
    close = 2 * count > len(near)
    distant = len(agree.intersection(far))

    def majority(j):
        return 2 * sum(votes[k][j] == -side for k in near) > len(near)

    rules = {
        "B": own and close,
        "C": own and 2 * distant > len(far),
        "Y": own and majority(0),
        "P": own and majority(1),
        "H": own and 2 * len(agree) > len(votes),
        "R": own,
        "L": close,
        "T": own and close and new,
    }
    p.update({k: -a / 2 for k, yes in rules.items() if yes})
    return p, (near, count, far, distant, len(votes), len(agree)) if own else None


def audit(rows):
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
        if "bond" not in head:
            continue
        m = head["year_end"]
        months.append(m)
        for k, c in cells.items():
            if not c["bond"]:
                continue
            near, count, far, distant, n, agree = c["bond"]
            f = c["forecast_sign"]
            vote = -f["A"]
            gain = vote * c["observed_sign"]
            selected = f["B"] == vote
            remote = f["C"] == vote
            expected += chance(n, agree, len(near)) * gain
            tag = ("neither", "near", "far", "both")[selected + 2 * remote]
            paths[tag].update(n=1, net=gain, gained=int(gain > 0), lost=int(gain < 0))
            risks[vote].append((selected, gain))
            ledger.append([t, k, vote, gain, near, count, far, distant, n, agree])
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


class Study:
    ARMS = Arms.ARMS
    PAIRS = Arms.PAIRS
    audit = staticmethod(audit)

    def __init__(self, books):
        self.refs = {id(a): b for a, b in (books, books[::-1])}

    def replay(self, windows, clock, book, ids, train):
        rows = base.replay(windows, clock, book, ids, train)
        cal = book[1][0][0][0]
        ref = self.refs[id(cal)]
        for w in rows:
            info = clock[w["origin"]]
            m = date.fromisoformat(info["reference_month"] + "-01")
            issued = info["issued_on"]
            evidence = links(cal, ref, m, issued)
            for k, c in w["cities"].items():
                f, record = decide(c["forecast_pct"], c["ticks"], evidence.get(k))
                w["cities"][k] = {**project(c, f), "bond": record, "issued": issued}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        flow.extra_checks(stats, transfer, checks)
        for name, g in (stats | transfer).items():
            for period in ("all", "recent"):
                z = g[period]
                b = z["audit"]["bond"]
                net = z["pairs"]["B-A"]["net"]
                if any(
                    sum(b[key].values()) != net
                    for key in ("cities", "years", "monthly")
                ):
                    raise ValueError("unmatched peer actions")
            z = g["all"]
            b = z["audit"]["bond"]
            net = z["pairs"]["B-A"]["net"]
            if name in ("joint", "market16"):
                checks[name + "_controls"] = all(
                    z["pairs"]["B-" + a]["net"] > 0 for a in "CYPHRLT"
                )
                for key in ("random_peers", "random_cities"):
                    checks[name + "_" + key] = net > b[key]
                for key in ("cities", "monthly"):
                    checks[name + "_omit_" + key] = net > max([0, *b[key].values()])
                checks[name + "_apart"] = b["apart"] > 0
            elif name in ("primary", "external"):
                checks[name + "_apart"] = b["apart"] >= 0 and b["apart_loss_sum"] <= 0
        return {}


def reconcile(results):
    current = results["revision"]
    for scope in ("results", "transfer"):
        for name, g in current[scope].items():
            early = results["initial"][scope][name]["all"]["audit"]["bond"]
            late = g["all"]["audit"]["bond"]
            late["unique"] = unique_actions(early, late, 0)
            if name in ("joint", "market16"):
                current["checks"][name + "_unique"] = late["unique"]["net"] > 0
