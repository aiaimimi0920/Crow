"""Evaluate the original 2017 release grouping, including all cyclic name placebos."""

from collections import Counter
from datetime import date
from math import prod

from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices

HOT = frozenset(
    [
        "北京",
        "天津",
        "上海",
        "南京",
        "无锡",
        "杭州",
        "合肥",
        "福州",
        "厦门",
        "济南",
        "郑州",
        "武汉",
        "广州",
        "深圳",
        "成都",
    ]
)
SOURCE = {
    "61e69d9f7530cce620314a75cbb1297da37dd83085da449adf340df95c9ac323": "https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1899812.html"
}
ARMS = "SHODEGRLP"
PAIRS = tuple(a + "-K" for a in ARMS) + ("S-N", "K-N", "K-J")


def rotations(keys):
    order = sorted(keys)
    return [
        frozenset(k for i, k in enumerate(order) if order[i - shift] in HOT)
        for shift in range(len(order))
    ]


def ahead(ticks, k, adj):
    def winners(pos):
        line = prod(2 * x - adj for x in ticks[k][pos : pos + 3])
        return {
            city
            for city, v in ticks.items()
            if city != k and prod(2 * x + adj for x in v[pos : pos + 3]) < line
        }

    return winners(0), winners(3)


def leads(wins, others):
    return tuple(bool(others) and 3 * len(w & others) >= 2 * len(others) for w in wins)


def assign(k, ticks, masks):
    strict = ahead(ticks, k, 1)
    raw = ahead(ticks, k, 0)
    peers = set(ticks) - {k}

    def group(mask):
        return peers & mask if k in mask else peers - mask

    local = group(masks[0])
    past, last = leads(strict, local)
    yes = past and last
    hot = k in masks[0]
    flags = (
        yes,
        yes and hot,
        yes and not hot,
        hot,
        not hot,
        all(leads(strict, peers)),
        all(leads(raw, local)),
        last,
        past,
    )
    return "".join(a for a, f in zip(ARMS, flags, strict=True) if f), [
        all(leads(strict, group(m))) for m in masks
    ]


def replay(rows, cal, peers):
    if (
        cal[date(2017, 12, 1)]["market_pages"] != SOURCE
        or cal[date(2017, 12, 1)]["public_by_day"] != "2018-01-18"
    ):
        raise ValueError("unmatched statistical release")
    masks = rotations(next(iter(peers.values()))[0]["cities"])
    out = []
    for w in rows:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        cs = {}
        ticks = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            values = dict.fromkeys(ARMS, f["K"])
            active = ""
            switches = []
            if t >= "2018-02" and f["S"] != f["K"]:
                if not ticks:
                    market = peers[t][0]
                    if (
                        market["issued_on"] != w["issued_on"]
                        or market["reference_month"] != w["reference_month"]
                    ):
                        raise ValueError("unmatched comparator month")
                    ticks = {
                        key: prices(cal, m, key, 6, w["issued_on"])
                        for key in market["cities"]
                    }
                active, switches = assign(k, ticks, masks)
                values.update(dict.fromkeys(active, -f["K"] / 2))
            cs[k] = {
                **project(c, {**values, "K": f["K"], "N": f["N"], "J": f["J"]}),
                "active": active,
                "switches": switches,
            }
        out.append({**w, "cities": cs})
    return out, len(masks), sorted(masks[0])


def audit(rows, n):
    tape = []
    monthly = []
    by_city = Counter()
    next_month = Counter()
    paired = Counter()
    shifts = [0] * n
    spaced = other = 0
    for i, w in enumerate(rows):
        t = w["origin"]
        net = 0
        high = Counter()
        low = Counter()
        for k, c in w["cities"].items():
            active = c["active"]
            if not active:
                continue
            y = c["observed_sign"]
            tape.append([t, k, active, y, c["observed_pct"], c["reverse"]])
            for j, changed in enumerate(c["switches"]):
                if changed:
                    shifts[j] += y
            if "S" in active:
                high[y] += 1
                net += y
                by_city[k] += y
                if i >= next_month[k]:
                    spaced += y
                    next_month[k] = i + 6
            else:
                low[y] += 1
        wins = high[1] * low[-1]
        losses = high[-1] * low[1]
        paired.update(
            wins=wins,
            losses=losses,
            months=int(bool(high and low)),
            mixed=int(wins + losses > 0),
        )
        monthly.append(net)
        if t[:4] not in ("2021", "2022", "2025"):
            other += net
    return {
        "ledger": tape,
        "paired": paired,
        "shifts": shifts,
        "ge": sum(q >= shifts[0] for q in shifts),
        "spaced": spaced,
        "omit_known": other,
        "drop_city": sum(monthly) - max([0, *by_city.values()]),
        "drop6": sum(monthly)
        - max([0] + [sum(monthly[j : j + 6]) for j in range(len(monthly) - 5)]),
    }


def evaluate(rows, prior, cal, peers):
    seq, n, hot = replay(rows, cal, peers)
    gates = {}
    out = {}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        z = summarize(batch, PAIRS)
        for k in "JNK":
            if z["scores"][k] != prior[tag]["scores"][k]:
                raise ValueError("different frozen scores")
        z["audit"] = audit(batch, n)
        p = z["pairs"]
        if (
            p["S-K"]["net"] != z["audit"]["shifts"][0]
            or p["S-K"]["net"] != p["H-K"]["net"] + p["O-K"]["net"]
        ):
            raise ValueError("different peer partitions")
        gates[tag] = all(
            p[k]["net"] > 0 and p[k]["mae_delta_pp"] <= 0 for k in ("S-N", "S-K")
        )
        out[tag] = z
    a = out["all"]["audit"]
    gates["stress"] = (
        min(a[k] for k in ("spaced", "omit_known", "drop6", "drop_city")) > 0
    )
    gates["intervals"] = all(
        v["S-K"]["hit_delta_pp"][0] > 0 for v in out["all"]["intervals"].values()
    )
    gates["placebo"] = 20 * a["ge"] <= n
    return {**out, "hot": hot, "gates": gates}
