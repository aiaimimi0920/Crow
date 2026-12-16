"""Use explicit local mortgage comparisons, never city names inferred from headlines."""

from collections import Counter, defaultdict
from datetime import date

from .city_resale_alarmcohort import distribution
from .city_resale_bjfunding import evidence
from .city_resale_fundwait import news
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

REPORTS = (
    (
        "9399046",
        -1,
        "广州 深圳",
        "广州、深圳、上海等地出现有的银行个人房贷额度紧张、放款周期拉长",
    ),
    (
        "9399224",
        -1,
        "合肥 杭州 西安",
        "合肥、杭州、西安及东莞等城也出现房贷放款周期拉长",
    ),
    (
        "9554321",
        -1,
        "深圳",
        "深圳某股份行支行客户经理称：“现在各大银行房贷都在收紧，放款没那么快了",
    ),
    (
        "9554321",
        -1,
        "广州",
        "中国银行广州分行相关负责人表示，受调控影响，该行房贷额度有一定压缩，放款时效有所减缓",
    ),
    ("9657110", 1, "广州", "广州较上月缩短40天以上"),
    (
        "9657110",
        1,
        "合肥 武汉 杭州 南京 厦门 成都",
        "合肥、武汉、杭州、南京、厦门、成都等二线城市平均放款周期均缩短20天以上",
    ),
    ("9658978", 1, "深圳", "深圳放款提速也与二手房成交量少有关"),
    (
        "9684003",
        1,
        "深圳",
        "调研北京、上海、深圳楼市了解到，房贷利率出现松动，放款明显提速",
    ),
    (
        "9975768",
        1,
        "广州",
        "广州某股份制银行个贷经理向记者称，该行当前房贷放款时间明显提速",
    ),
)


def local(items, cities):
    groups = defaultdict(list)
    for key, s, names, marker in REPORTS:
        day = date.fromisoformat(items[key]["published"])
        for k in names.split():
            if k not in cities or k == "北京" or k not in marker:
                raise ValueError("unmatched city")
            groups[k].append((day, key, s, None, None))
    for events in groups.values():
        if len({r[1] for r in events}) != len(events):
            raise ValueError("duplicate city article")
        events.sort()
    return groups


def replay(g, groups, delay):
    start = date.min
    seq = []
    press = {}
    for w in g["windows"]:
        t = date.fromisoformat(w["origin"])
        end = date.fromisoformat(w["issued_on"])
        rows = {}
        for k, events in groups.items():
            current = evidence(events, t.replace(day=1), start, end, delay)
            later = news(events, t, end, "delay" if delay else "public")
            if not current["reports"] and not later:
                continue
            s = current["speed"]
            h = w["cities"][k]["forecast_sign"]["A"]
            a = ("PB" if s < 0 else "PC") if h * s < 0 else ""
            if later and h * later["vote"] < 0:
                a += "D"
            press.setdefault(w["origin"], {})[k] = {
                "ids": current["reports"],
                "vote": s,
                "wait": later,
            }
            if a:
                rows[k] = {"actions": a}
        start = end
        seq.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return seq, press


def matched(seq, keys):
    hist = Counter({0: 1})
    for w in seq:
        for h in (-1, 1):
            pool = {
                k: -h * c["observed_sign"]
                for k, c in w["cities"].items()
                if k in keys and k != "北京" and c["forecast_sign"]["A"] == h
            }
            n = sum("P" in w["rows"].get(k, {}).get("actions", "") for k in pool)
            if not n:
                continue
            counts = distribution(list(pool.values()), n)
            merged = Counter()
            for x, u in hist.items():
                for y, v in counts.items():
                    merged[x + y] += u * v
            hist = merged
    return {str(k): v for k, v in sorted(hist.items()) if v}
