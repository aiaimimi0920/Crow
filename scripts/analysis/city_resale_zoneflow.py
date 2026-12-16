"""Evaluate the regional component of national new-property sales, using original releases."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_signedlad import bucket
from .run_city_buyer_funds import latest

# U is reserved for the coverage reference by project().
CONTROLS = ("L", "C", "P", "Q", "D", "R", "U1", "V")
PAIRS = (
    tuple("S-" + k for k in ("X", "N", *CONTROLS))
    + tuple(k + "-X" for k in CONTROLS)
    + ("X-N", "A-N")
)
CITIES = {
    "E": "北京 温州 天津 青岛 济南 广州 深圳 福州 厦门 石家庄 唐山 无锡 徐州 扬州 惠州 湛江 海口 三亚 秦皇岛 烟台 济宁 泉州 韶关 南京 杭州 宁波",
    "C": "武汉 宜昌 长沙 太原 蚌埠 平顶山 安庆 赣州 襄阳 岳阳 常德 合肥 郑州 洛阳 南昌 九江",
    "W": "成都 重庆 西安 呼和浩特 兰州 西宁 银川 乌鲁木齐 包头 北海 泸州 南充 遵义 大理 昆明 贵阳 南宁 桂林",
    "N": "沈阳 锦州 吉林 牡丹江 哈尔滨 长春 大连 丹东",
}
ZONE = {k: g for g, v in CITIES.items() for k in v.split()}


def area(k, sales):
    g = ZONE[k]
    if g == "N" and "N" not in sales:
        return "E" if k in ("沈阳", "锦州", "大连", "丹东") else "C"
    return g


def joint(a, b):
    return direction(a) if a * b > 0 else 0


def votes(sales, g):
    zones = "ECWN" if "N" in sales else "ECW"

    def gap(z):
        a, b = [sales[z][i] - sales["A"][i] for i in (1, 3)]
        return [direction(v) if abs(v) > 1 else 0 for v in (a, b)]

    i = zones.index(g)
    p, q = gap(g)
    s = joint(p, q)
    local = joint(sales[g][1], sales[g][3])
    return {
        "S": s,
        "P": p,
        "Q": q,
        "C": joint(sales["A"][1], sales["A"][3]),
        "L": local,
        "R": joint(local, s),
        "U1": joint(*gap(zones[(i + 1) % len(zones)])),
        "V": joint(*gap(zones[i - 1])),
    }


def choose(x, old, signals):
    points = dict.fromkeys(("S", *CONTROLS), x)
    if signals and direction(x) * direction(old) == -1:
        points["D"] = -x / 2
        for key, v in signals.items():
            if v == direction(old):
                points[key] = -x / 2
    return points


def replay(rows, reports):
    out = []
    prev = {}
    for row in rows:
        t = row["origin"]
        r = latest(reports, t, row["issued_on"]) if t >= "2013-05-01" else None
        sales = r["sales"] if r else None
        if prev and (
            prev.keys() != row["cities"].keys()
            or str(add_months(date.fromisoformat(t).replace(day=1), -1))[:7]
            != out[-1]["origin"][:7]
        ):
            raise ValueError("noncontiguous forecast grid")
        lookup = {g: votes(sales, g) for g in sales if g != "A"} if sales else {}
        cs = {}
        for k, c in row["cities"].items():
            f = c["forecast_pct"]
            zone = area(k, sales) if sales else None
            signals = lookup.get(zone)
            points = choose(f["X"], prev.get(k, 0), signals)
            cs[k] = {
                **project(c, {**f, **points}),
                "zone": zone,
                "vote": signals["S"] if signals else None,
            }
        out.append(
            {
                **row,
                "cities": cs,
                "report": r["observation_month"] if r else None,
                "votes": lookup,
            }
        )
        if t >= "2013-05-01":
            prev = {k: c["forecast_pct"]["X"] for k, c in cs.items()}
    return out


def audit(rows):
    by = defaultdict(Counter)
    cities = Counter()
    months = Counter()
    tape = []
    counts = Counter()
    details = []
    pairs = []
    for row in rows:
        m = row["report"]
        state = "used" if row["votes"] else "excluded" if m else "missing"
        counts[state] += 1
        strata = defaultdict(Counter)
        acted = []
        for k, c in row["cities"].items():
            x = c["forecast_pct"]["X"]
            s = direction(x)
            if not s or c["vote"] is None:
                continue
            support = s * c["vote"]
            correct = s * c["observed_sign"]
            if correct:
                strata[s, bucket(x)][support, correct] += 1
            f = c["forecast_sign"]
            flip = f["D"] != s
            for key in (
                str(support),
                ("flip" if flip else "steady") + "/" + str(support),
            ):
                by[key]["n"] += 1
                by[key]["opposite"] += int(correct < 0)
            if not flip:
                continue
            acts = [j for j in ("S", *CONTROLS) if f[j] != s]
            acted.append([k, c["zone"], acts, -correct])
            if "S" in acts:
                tape.append(
                    [row["issued_on"], m, k, row["origin"], -correct, c["zone"]]
                )
                cities[k] -= correct
                months[m] -= correct
        win = sum(v[1, 1] * v[-1, -1] for v in strata.values())
        loss = sum(v[1, -1] * v[-1, 1] for v in strata.values())
        pairs.append([win, loss])
        details.append([row["origin"], row["issued_on"], m, row["votes"], acted])
    monthly = [sum(x[3] for x in d[-1] if "S" in x[2]) for d in details]
    net = sum(monthly)
    return {
        "ledger": tape,
        "reports": details,
        "coverage": dict(counts),
        "by": dict(by),
        "pairs": pairs,
        "wins": sum(x for x, _ in pairs),
        "losses": sum(y for _, y in pairs),
        "stress": {
            "drop_city": net - max([0, *cities.values()]),
            "drop_report": net - max([0, *months.values()]),
            "outside": sum(v for m, v in months.items() if not m.startswith("2023")),
            "drop12": net
            - max([0] + [sum(monthly[i : i + 12]) for i in range(len(monthly) - 11)]),
        },
    }


def evaluate(rows, prior):
    out = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        z = summarize(seq, PAIRS)
        if any(z["scores"][j] != prior[tag]["scores"][j] for j in "NAX"):
            raise ValueError("unmatched parent scores")
        out[tag] = {**z, "audit": audit(seq)}
    return out


def accepted(results):
    for tag in ("all", "recent"):
        for key in ("S-X", "S-N"):
            p = results[tag]["pairs"][key]
            if p["net"] <= 0 or p["mae_delta_pp"] > 1e-10:
                return False
    full = results["all"]
    return (
        min(full["pairs"]["S-" + k]["net"] for k in CONTROLS) > 0
        and min(full["audit"]["stress"].values()) > 0
        and results["unique"]["net"] > 0
        and min(v["S-X"]["hit_delta_pp"][0] for v in full["intervals"].values()) > 0
    )
