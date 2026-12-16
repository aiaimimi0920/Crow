"""Map official monthly ranks to the baseline's down-count, retaining unresolved ties."""

from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from itertools import combinations

from . import city_resale_dualorigin as union
from . import city_resale_spellnews as check
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_demandhorizon import summarize
from .city_resale_monthly import select
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def assignment(tick, others, down, margin):
    low = sum(x < tick - margin for x in others)
    high = sum(x > tick + margin for x in others)
    return int(low >= down) - int(high >= len(others) - down)


def classify(cities, obs):
    signs = {
        k: c["forecast_sign"]["B"] for k, c in cities.items() if c["forecast_sign"]["B"]
    }
    columns = [[obs[k][i] for k in signs] for i in range(2)]
    down = sum(s < 0 for s in signs.values())
    decisions = {}
    for k, s in signs.items():

        def conflicts(margin, values=obs[k], direction=s):
            return [
                assignment(v, col, down, margin) == -direction
                for v, col in zip(values, columns, strict=True)
            ]

        used, new = conflicts(1)
        both = used and new
        decisions[k] = {
            "B": both,
            "C": new,
            "Y": used,
            "P": all(conflicts(0)),
            "H": both and all(s * (q - 1000) < 0 for q in obs[k]),
            "R": both and s == cities[k]["forecast_sign"]["N"],
        }
    return decisions


def replay(windows, clock, book, ids, train):
    data, (base, panels) = book
    out = []
    for w in union.replay(windows, clock, (data, base), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        obs = {
            k: tuple(prices(cal, m, k, 1, info["issued_on"])[0] for cal in base[0])
            for k in w["cities"]
        }
        decisions = classify(w["cities"], obs)
        prior = bool(select(panels, t, t, 2))
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            a = f["B"]
            p = dict.fromkeys(ARMS, a)
            p.update(N=f["N"], D=f["D"])
            p.update({arm: -a / 2 for arm, on in decisions.get(k, {}).items() if on})
            cells[k] = {
                **project(c, p),
                "year_end": info["reference_month"],
                "prior": prior,
                "ticks": obs[k],
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    out = yearly.audit(rows)
    groups = defaultdict(list)
    years = Counter()
    phases = [0] * 6
    events = []
    seen = {}
    balances = {}
    for i, w in enumerate(rows):
        t = w["origin"]
        diff = 0
        for k, c in w["cities"].items():
            if "prior" not in c:
                continue
            tag = "included" if c["prior"] else "remaining"
            groups[tag].append(c)
            years[t[:4]] += 0
            f = c["forecast_sign"]
            if f["B"] == f["A"]:
                continue
            gain = f["B"] * c["observed_sign"]
            diff += f["B"]
            years[t[:4]] += gain
            phases[(int(t[5:7]) - 1) % 6] += gain
            events.append([t, k, gain])
            groups["to_up" if f["B"] > 0 else "to_down"].append(c)
            if i >= seen.get(k, -6) + 6:
                seen[k] = i
                groups["spaced"].append(c)
        if diff:
            balances[t] = diff
    out["changes"] = {k: paired(g, "B", "A") for k, g in groups.items()}
    out["balance"] = balances
    out["actions"] = {
        "events": events,
        "phases": phases,
        "spaced": paired(groups["spaced"], "B", "A"),
        "without_two": sum(sorted(years.values())[:-2]),
    }
    if len(rows[0]["cities"]) in (52, 16):
        out["ranking"] = ranking(rows)
    return out


def ranking(rows):
    groups = defaultdict(lambda: defaultdict(list))
    for w in rows:
        cities = w["cities"]
        month = defaultdict(lambda: defaultdict(list))
        for k, j in combinations(cities, 2):
            c, b = cities[k], cities[j]
            y = direction(c["observed_pct"] - b["observed_pct"])
            used, new = [x - z for x, z in zip(c["ticks"], b["ticks"], strict=True)]
            if not y or min(abs(used), abs(new)) <= 1:
                continue
            tags = ["all", "included" if c["prior"] else "remaining"]
            if not {k, j} & {"北京", "深圳"}:
                tags.append("outside")
            if c["observed_sign"] * b["observed_sign"] < 0:
                tags.append("opposite")
                if c["forecast_sign"]["A"] * b["forecast_sign"]["A"] < 0:
                    tags.append("disagree")
            for tag in tags:
                for key, d in (("used", used), ("new", new)):
                    month[tag][key].append(y if d > 0 else -y)
        for tag, metrics in month.items():
            for key, seq in metrics.items():
                groups[tag][key].append(seq)
    return {
        tag: {k: summarize(seqs) for k, seqs in g.items()} for tag, g in groups.items()
    }


def extra_checks(stats, transfer, checks):
    check.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        changes = g["all"]["audit"]["changes"]
        checks[name + "_remaining"] = changes["remaining"]["net"] > 0
        rem = g["all"]["audit"]["ranking"]["remaining"]
        checks[name + "_ranking"] = Fraction(rem["new"]["mean"]) > Fraction(
            rem["used"]["mean"]
        )
    return {}
