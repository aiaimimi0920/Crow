"""Evaluate the fixed 2011 NBS urban roster against equal-size within-month picks."""

from collections import defaultdict
from datetime import date
from fractions import Fraction

from . import city_resale_rolloff as trend
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_resale_headwind import demand
from .city_resale_netflat import certain
from .city_reversal_metrics import paired

ARMS = "NBDMOIEL"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
ROSTER = frozenset(
    [
        "北京",
        "天津",
        "石家庄",
        "太原",
        "呼和浩特",
        "沈阳",
        "大连",
        "长春",
        "哈尔滨",
        "南京",
        "杭州",
        "宁波",
        "合肥",
        "福州",
        "厦门",
        "南昌",
        "济南",
        "青岛",
        "郑州",
        "武汉",
        "长沙",
        "广州",
        "深圳",
        "南宁",
        "海口",
        "重庆",
        "成都",
        "贵阳",
        "昆明",
        "西安",
        "兰州",
        "西宁",
        "银川",
        "乌鲁木齐",
    ]
)


def actions(city, s, local, poll, level):
    if not s or s != local or not poll:
        return {}
    member = city in ROSTER
    plan = poll[2] * s < 0
    net = level * s < 0
    joint = plan and net
    return {
        "B": joint and member,
        "M": joint,
        "O": joint and not member,
        "I": member and plan,
        "E": member and net,
        "L": member,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, surveys, records) = book
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        at = info["issued_on"]
        poll, level, _ = demand(records, surveys, t, at)
        m = date.fromisoformat(info["reference_month"] + "-01")
        cells = {}
        for k, c in w["cities"].items():
            d = c["forecast_pct"]["B"]
            p = dict.fromkeys(ARMS, d)
            p["N"] = c["forecast_pct"]["N"]
            local = certain(prices(pair[0], m, k, 3, at))
            flags = actions(k, direction(d), local, poll, level)
            p.update({a: -d / 2 for a, yes in flags.items() if yes})
            cells[k] = {**project(c, p), "group": ids[k]}
        out.append({"origin": t, "cities": cells})
    return out


def random_pick(groups):
    expected = Fraction()
    mixed = 0
    actual = 0
    for changes in groups.values():
        n = sum(include for include, _ in changes)
        mixed += int(0 < n < len(changes))
        expected += Fraction(n * sum(y for _, y in changes), len(changes))
        actual += sum(y for include, y in changes if include)
    return {
        "expected": float(expected),
        "actual": actual,
        "mixed": mixed,
        "groups": len(groups),
    }


def audit(rows):
    by = defaultdict(list)
    events = []
    last = {}
    pools = defaultdict(list)
    outside = defaultdict(list)
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for name in trend.periods(t):
            by[name].extend(cs.values())
        if not t.startswith("2015"):
            by["no_2015"].extend(cs.values())
            if not t.startswith("2023"):
                by["outside"].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            if k in ROSTER and c["group"] in ("fresh", "replication", "wide"):
                by["rest"].append(c)
            p = c["forecast_sign"]
            s = p["D"]
            if s == p["M"]:
                continue
            gain = int(-s == c["observed_sign"]) - int(s == c["observed_sign"])
            pick = k in ROSTER
            pools[t, s].append((pick, gain))
            if not t.startswith("2015"):
                outside[t, s].append((pick, gain))
            events.append([t, k, s, pick, gain])
            if pick:
                if k not in last or i - last[k] >= 6:
                    last[k] = i
                    by["spaced"].append(c)
                by[t[:4]].append(c)
                by["to_down" if s > 0 else "to_up"].append(c)
    return {
        "selection": random_pick(pools),
        "later": random_pick(outside),
        "events": events,
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    g = stats["joint"]["all"]
    for tag in ("rest", "outside", "spaced", "no_2015"):
        z = g["audit"]["slices"].get(tag)
        checks[tag] = bool(z and z["B"]["net"] > z["D"]["net"])
    for a in "IELM":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    for name in ("selection", "later"):
        z = g["audit"][name]
        checks["beat_" + name] = z["actual"] > z["expected"]
    for group in [*stats.values(), *transfer.values()]:
        for period in ("all", "recent"):
            part = group[period]
            if part["audit"]["selection"]["actual"] != part["pairs"]["B-D"]["net"]:
                raise ValueError("unmatched urban selection")
    return {}
