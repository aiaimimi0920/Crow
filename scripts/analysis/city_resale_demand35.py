"""Compare successive resale demand estimates without backdating later disclosures."""

import csv
import re
from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import fsum
from statistics import median

from .city_resale_bullmix import dedup
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthbase import score
from .city_resale_synthfold import amount, passes
from .city_resale_synthgap import outside
from .city_resale_synthrate import capped
from .city_resale_turnfern import settle
from .city_resale_whmix import month
from .run_city_search_pressure import entry

PAGES = {
    "2025-08": 20,
    "2025-09": 21,
    "2025-10": 21,
    "2025-11": 27,
    "2026-01": 31,
    "2026-02": 31,
}
CITIES = {
    "北京",
    "天津",
    "重庆",
    "深圳",
    "广州",
    "杭州",
    "南京",
    "武汉",
    "成都",
    "大连",
    "厦门",
    "西安",
    "长沙",
    "宁波",
    "无锡",
    "福州",
    "沈阳",
    "青岛",
    "济南",
    "南昌",
    "合肥",
    "郑州",
    "石家庄",
    "长春",
    "哈尔滨",
    "南宁",
    "贵阳",
    "惠州",
}


def load(raw, catalog):
    reports = {}
    for row in csv.DictReader(catalog.decode().splitlines(), strict=True):
        r = entry(row)
        m = r["observation_month"]
        if m not in PAGES:
            continue
        if m in reports or int(r["pages"]) != PAGES[m] + 2:
            raise ValueError("unexpected appendix")
        reports[m] = {
            "public": r["public_by"],
            "retrieved": r["downloaded_at"][:10],
            "est": {},
            "reported": {},
            "extra": {},
        }
    reader = csv.DictReader(raw.decode().splitlines(), strict=True)
    if reports.keys() != PAGES.keys() or reader.fieldnames != [
        "period",
        "page",
        "jpeg_sha256",
        "city",
        "first",
        "second",
        "third",
    ]:
        raise ValueError("unexpected table")
    for r in reader:
        m, k = r["period"], r["city"]
        if (
            None in r
            or None in r.values()
            or m not in reports
            or k not in CITIES
            or k in reports[m]["est"]
            or r["page"] != str(PAGES[m])
            or not re.fullmatch("[0-9a-f]{64}", r["jpeg_sha256"])
            or any(
                not re.fullmatch("[1-9][0-9]{2,4}", r[x])
                for x in ("first", "second", "third")
            )
        ):
            raise ValueError("invalid appendix row")
        v = reports[m]
        if v.setdefault("image", r["jpeg_sha256"]) != r["jpeg_sha256"]:
            raise ValueError("mixed appendix")
        # Extra means next forecast in 2025, earlier reported count in 2026.
        fields = (
            ("reported", "est", "extra") if m < "2026" else ("extra", "reported", "est")
        )
        for name, col in zip(fields, ("first", "second", "third"), strict=True):
            v[name][k] = int(r[col])
    if any(v["est"].keys() != CITIES for v in reports.values()):
        raise ValueError("partial appendix")
    return reports


def signal(book, t, day, clock):
    m = month(t, -1)
    if m not in book or book[m][clock] >= day:
        return None
    now = book[m]
    previous = None
    prior = {}
    for lag, key in ((-2, "est"), (-3, "extra")):
        u = month(t, lag)
        if u in book and book[u][clock] < now[clock] and (key == "est" or u < "2026"):
            previous, prior = u, book[u][key]
            break
    e = {k: Fraction(n, now["reported"][k]) for k, n in now["est"].items()}
    s = {k: Fraction(now["reported"][k], n) for k, n in prior.items()}
    cut_e = median(e.values())
    cut_s = max(1, median(s.values())) if s else 1
    info = {"period": m, "available": now[clock], "prior": previous}
    cells = {}
    for k, x in e.items():
        strong = x > cut_e
        beat = k in s and s[k] > cut_s
        cells[k] = {
            "est": now["est"][k],
            "reported": now["reported"][k],
            "prior": prior.get(k),
            "actions": ("P" if strong and beat else "")
            + ("B" if beat else "")
            + ("C" if strong else ""),
        }
    return info, cells


def match(batch):
    count = sum("P" in r["actions"] for r in batch)
    for r in sorted(batch, key=lambda r: (-r["cap"], r["city"]))[:count]:
        r["actions"] += "D"


def plan(tape, stage, book, cal, caps, groups):
    rows = {a: [] for a in GROUPS}
    times = {}
    for t, issued, cells in tape:
        if signal(book, t, issued, "retrieved"):
            raise ValueError("review retrieval clock")
        data = signal(book, t, issued, "public")
        if data is None:
            continue
        times[t], obs = data
        ref = month(t, -2 if stage == "initial" else -1)
        day, ticks = cal[date.fromisoformat(ref + "-01")]
        if str(day) > issued or not obs.keys() <= cells.keys():
            raise ValueError("missing release")
        for a in GROUPS:
            batch = []
            for k in sorted(obs.keys() & set(groups[a])):
                cap = caps[t, k]
                if cap >= 0 or ticks[k] > 1000:
                    continue
                f = cells[k]["R"]
                batch.append(
                    {
                        **obs[k],
                        "origin": t,
                        "issued": issued,
                        "stage": stage,
                        "city": k,
                        "month": ref,
                        "tick": ticks[k],
                        "R": f,
                        "cap": cap,
                        "h": -1,
                        "value": amount(f, cap),
                    }
                )
            match(batch)
            rows[a].extend(batch)
    return times, rows


def contrast(rows, cut):
    by_month = defaultdict(list)
    for r in rows:
        by_month[r["origin"]].append(r)
    ranks = {a: [0, 0] for a in ("E", "S", "cap", "cap_with_S")}

    def features(r):
        v = {"E": Fraction(r["est"], r["reported"]), "cap": r["cap"]}
        if r["prior"]:
            v.update(S=Fraction(r["reported"], r["prior"]), cap_with_S=r["cap"])
        return v

    monthly = {}
    for t, batch in by_month.items():
        up = [r for r in batch if r["net"] > 0]
        down = [r for r in batch if r["net"] < 0]
        for pos in up:
            for neg in down:
                x, y = features(pos), features(neg)
                for name in x.keys() & y.keys():
                    ranks[name][0] += (x[name] > y[name]) + (x[name] >= y[name])
                    ranks[name][1] += 2
        chosen = [r for r in batch if "P" in r["actions"]]
        monthly[t] = [
            len(batch),
            len(up),
            len(down),
            len(chosen),
            sum(r["net"] for r in chosen),
        ]
    return {
        "months": monthly,
        "ranks": ranks,
        "expected": fsum(n * (u - d) / total for total, u, d, n, _ in monthly.values()),
        "before_six": sum(v[-1] for t, v in monthly.items() if t < cut),
    }


def assess(tape, rows, base, targets, cal):
    settle(rows, targets, cal)
    for r in rows:
        y = r["y"] = targets[r["origin"], r["city"]][0]
        loss = abs(y - r["cap"])
        r.update(delta=abs(y - r["value"]) - loss, half=abs(y + r["value"]) - loss)
    q = {"ledger": rows, "contrast": contrast(rows, tape[-6][0])}
    for tag, valid in (
        ("all", lambda r: True),
        ("recent", lambda r: r["origin"] >= tape[-70][0]),
        ("late", lambda r: r["origin"] >= tape[-52][0]),
        ("other", lambda r: r["city"] != "北京"),
        ("outside", lambda r: outside(r["origin"])),
    ):
        part = [r for r in rows if valid(r)]
        z = q[tag] = score(part, base[tag], tape[-5][0])
        z["shrink"] = (
            z["scores"]["cap"]["mae"]
            + fsum(r["half"] for r in part if "P" in r["actions"]) / z["n"]
        )
    return q


def qualify(q):
    if (
        not passes(q)
        or q["contrast"]["before_six"] <= 0
        or q["all"]["audit"]["P"]["net"] <= q["contrast"]["expected"]
    ):
        return False
    for tag in ("all", "recent"):
        z = q[tag]["scores"]
        if z["P"]["mae"] > q[tag]["shrink"] or any(
            z["P"]["hits"] <= z[a]["hits"] or z["P"]["mae"] > z[a]["mae"] for a in "BC"
        ):
            return False
    return True


def replay(panel, old, cal, prior, book, span, mirror):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        caps = capped(tape, g["groups"], span[s], mirror[s])
        times, parts = plan(tape, s, book, cal, caps, g["groups"])
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}, "timeline": times}
        for a in GROUPS:
            z[a] = assess(tape, parts[a], prior[s]["archive"][a], targets, cal)
    for a in GROUPS:
        pair = dedup([r for z in out.values() for r in z[a]["ledger"]], "P")
        for z in out.values():
            z[a]["paired"] = pair
            z["checks"][a] = qualify(z[a])
    return out
