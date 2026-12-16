"""Conditional controls for administrative scope and reporting history."""

from collections import Counter, defaultdict
from math import comb, fsum

from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure, qualifies

CENTERS = frozenset(
    [
        "北京",
        "天津",
        "重庆",
        "石家庄",
        "太原",
        "呼和浩特",
        "沈阳",
        "长春",
        "哈尔滨",
        "南京",
        "杭州",
        "合肥",
        "福州",
        "南昌",
        "济南",
        "郑州",
        "武汉",
        "长沙",
        "广州",
        "南宁",
        "海口",
        "成都",
        "贵阳",
        "昆明",
        "西安",
        "兰州",
        "西宁",
        "银川",
        "乌鲁木齐",
        "大连",
        "青岛",
        "宁波",
        "厦门",
        "深圳",
    ]
)
CONCENTRATED = {"北京", "成都", "南昌"}
STRATA = (
    ("origin",),
    ("origin", "center"),
    ("year", "center"),
    ("city",),
    ("city", "year"),
)


def route(r, group):
    seen = "P" in r["actions"]
    center = r["city"] in CENTERS
    flags = (
        ("P" if seen else "")
        + ("B" if center else "")
        + ("C" if center and r["last"] is None else "")
        + ("D" if seen and not center else "")
    )
    return dict(r, group=group, center=center, year=r["origin"][:4], actions=flags)


def histogram(rows, n):
    counts = Counter(r["net"] for r in rows)
    plus, flat, minus = counts[1], counts[0], counts[-1]
    if plus + flat + minus != len(rows) or not 0 <= n <= len(rows):
        raise ValueError("invalid turn or sample size")
    result = Counter()
    for up in range(min(n, plus) + 1):
        for down in range(max(0, n - up - flat), min(n - up, minus) + 1):
            result[up - down] += (
                comb(plus, up) * comb(minus, down) * comb(flat, n - up - down)
            )
    return result


def reassign(rows, keys):
    strata = defaultdict(list)
    for r in rows:
        strata[r["group"], *(r[k] for k in keys)].append(r)
    hist = Counter({0: 1})
    count = free = movable = net = observed = 0
    for v in strata.values():
        actions = [r["net"] for r in v if "P" in r["actions"]]
        n = len(actions)
        observed += sum(actions)
        count += n
        if 0 < n < len(v):
            free += 1
            movable += n
            net += sum(actions)
        subtotal = histogram(v, n)
        updated = Counter()
        for x, c in hist.items():
            for y, d in subtotal.items():
                updated[x + y] += c * d
        hist = updated
    total = sum(hist.values())
    return {
        "n": count,
        "free": free,
        "movable": movable,
        "free_net": net,
        "net": observed,
        "expected": sum(x * c for x, c in hist.items()) / total,
        "distribution": sorted([x, c] for x, c in hist.items()),
        "count": total,
        "at_least": sum(c for x, c in hist.items() if x >= observed),
    }


def describe(rows, last):
    selected = [r for r in rows if "P" in r["actions"]]
    removed = {}
    for mode in ("cities", "year", "both", "early"):
        part = [
            r
            for r in selected
            if (mode == "year" or r["city"] not in CONCENTRATED)
            and (mode == "cities" or r["year"] != "2019")
            and (mode != "early" or r["origin"] < last)
        ]
        removed[mode] = {
            "n": len(part),
            "net": sum(r["net"] for r in part),
            "adverse": sum(r["adverse"] for r in part),
            "delta": fsum(r["delta"] for r in part),
        }
    return {
        "audit": {a: pressure(rows, a, last) for a in "PBCD"},
        "removed": removed,
        "matched": {"_".join(keys): reassign(rows, keys) for keys in STRATA},
    }


def check(study):
    if not qualifies(study, "P") or study["audit"]["C"]["net"] <= 0:
        return False
    if any(min(q["net"], q["adverse"]) <= 0 for q in study["removed"].values()):
        return False
    return all(
        study["matched"][k]["net"] > study["matched"][k]["expected"]
        for k in ("origin_center", "city")
    )


def replay(g, stage, cal, old, parent):
    tape = calls(g, old, stage, cal)
    targets = labels(g["windows"], cal)
    result = {"checks": {"independent": False}}
    pooled = []
    for key in GROUPS:
        ref = parent[key]
        rows = [route(r, key) for r in ref["ledger"]]
        pooled.extend(rows)
        study = result[key] = describe(rows, tape[-5][0])
        study["ledger"] = rows
        for tag, i in (("all", 0 if key == "primary" else 19), ("recent", -70)):
            subset = [r for r in rows if r["origin"] >= tape[i][0]]
            z = study[tag] = evaluate(tape[i:], g["groups"][key], targets, subset)
            if any(z["scores"][a] != ref[tag]["scores"][a] for a in "JARP"):
                raise ValueError("changed reference scores")
        result["checks"][key] = check(study)
    result["pooled"] = describe(pooled, tape[-5][0])
    return result
