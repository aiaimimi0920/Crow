"""Measure positive and negative transition rates on their own populations at risk."""

from collections import defaultdict
from itertools import pairwise
from statistics import fmean

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_dipcap import prepare
from .city_resale_fernfold import panels
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_synthbase import score
from .city_resale_synthfold import amount, passes
from .city_resale_synthgap import outside
from .city_resale_turnfern import settle
from .city_resale_whmix import month


def donors(groups):
    pools = panels(groups)
    pools.pop("simple")
    return {
        k: sorted(j for members in pools.values() if k not in members for j in members)
        for a in GROUPS
        for k in groups[a]
    }


def count(before, cells, peers):
    totals = [0, 0, 0, 0]
    for j in peers:
        old = direction(before[j]["R"])
        now = direction(cells[j]["R"])
        if not old or not now:
            continue
        index = 0 if old < 0 else 2
        totals[index] += 1
        totals[index + 1] += int(old != now)
    return totals


def signal(row):
    n, u, h, d = row
    return n > 0 and h > 0 and u * h > d * n


def classify(recent):
    if len(recent) < 3:
        return None, "", False
    last = recent[-1]
    quarter = list(map(sum, zip(*recent[-3:], strict=True)))
    one = signal(last)
    three = signal(quarter)
    raw = all(v[1] > v[3] for v in (last, quarter))
    common = raw and min(last[0], last[2], quarter[0], quarter[2]) > 0
    flags = (
        ("P" if one and three else "")
        + ("B" if one else "")
        + ("C" if three else "")
        + ("D" if raw else "")
    )
    return quarter, flags, common


def plan(tape, stage, pools, caps):
    history = defaultdict(list)
    rows = []
    for (u, previous, before), (t, day, cells) in pairwise(tape[19:]):
        if (
            previous >= day
            or month(t, -1) != u[:7]
            or before.keys() != cells.keys()
            or set(pools) != cells.keys()
            or len(cells) != 68
        ):
            raise ValueError("different or incomplete issue")
        for peers in sorted({tuple(v) for v in pools.values()}):
            history[peers].append(count(before, cells, peers))
        for k in sorted(cells):
            f = cells[k]["R"]
            if not direction(before[k]["R"]) > 0 > direction(f):
                continue
            peers = tuple(pools[k])
            if k in peers or len(peers) not in (32, 48):
                raise ValueError("invalid external group")
            recent = history[peers]
            quarter, mask, common = classify(recent)
            cap = caps[t, k]
            overlap = direction(cap) > 0
            r = {
                "origin": t,
                "city": k,
                "stage": stage,
                "issued": day,
                "month": month(t, -2 if stage == "initial" else -1),
                "R": f,
                "h": -1,
                "cap": cap,
                "overlap": overlap,
                "value": cap if overlap else amount(f, cap),
                "last": recent[-1],
                "quarter": quarter,
                "mask": mask,
                "common": common,
                "actions": "" if overlap else mask,
                "market": fmean(cells[j]["R"] for j in peers),
            }
            rows.append(r)
    return rows


def settle_calls(rows, targets, pools, cal):
    settle(rows, targets, cal)
    for r in rows:
        t, k = r["origin"], r["city"]
        realized = fmean(targets[t, j][0] for j in pools[k])
        y = targets[t, k][0]
        base = abs(r["cap"] - y)
        r.update(
            y=y,
            bias=r["market"] - realized,
            delta=abs(r["value"] - y) - base,
            half=abs(r["value"] + y) - base,
        )


def describe(batch, universe):
    monthly = defaultdict(list)
    for r in batch:
        monthly[r["origin"]].append(r)
    n = sum(r["net"] for r in batch)
    sizes = {t: sum(x["origin"] == t for x in universe) for t in monthly}
    available = {
        t: [len(v), sizes[t], sum(x["net"] for x in v)] for t, v in monthly.items()
    }
    return {
        "n": len(batch),
        "net": n,
        "months": available,
        "drop_month": n - max([0, *(v[2] for v in available.values())]),
        "small": [min(r["last"][0], r["last"][2]) for r in batch],
        "bias": fmean(r["bias"] for r in batch) if batch else None,
        "monthly": fmean(fmean(r["bias"] for r in v) for v in monthly.values())
        if batch
        else None,
    }


def detail(rows):
    out = {}
    for overlap in (False, True):
        pool = [r for r in rows if r["overlap"] == overlap and r["quarter"] is not None]
        selections = defaultdict(list)
        for r in pool:
            p, d = "P" in r["mask"], "D" in r["mask"]
            if p:
                selections["P"].append(r)
            if d:
                selections["D"].append(r)
            if r["common"]:
                selections["common"].append(r)
            selections[
                "both" if p and d else "rate" if p else "raw" if d else "neither"
            ].append(r)
        out["prior" if overlap else "open"] = {
            a: describe(selections[a], pool)
            for a in ("P", "D", "common", "both", "rate", "raw", "neither")
        }
    return out


def inspect(rows, seq, previous):
    q = {"ledger": rows, "detail": detail(rows)}
    for tag, test in (
        ("all", lambda r: True),
        ("recent", lambda r: r["origin"] >= seq[-70][0]),
        ("late", lambda r: r["origin"] >= seq[-52][0]),
        ("outside", lambda r: outside(r["origin"])),
        ("other", lambda r: r["city"] != "北京"),
    ):
        base = previous[tag]
        v = q[tag] = score([r for r in rows if test(r)], base, seq[-5][0])
        v["scores"].update(base=base["scores"]["B"], fold=base["scores"]["D"])
    return q


def qualifies(q):
    if not passes(q):
        return False
    for tag in ("all", "recent"):
        v = q[tag]["scores"]
        for a in ("base", "fold", "B", "C"):
            if (
                v["P"]["hits"] <= v[a]["hits"]
                or v["P"]["coverage"] < v[a]["coverage"]
                or v["P"]["mae"] > v[a]["mae"]
            ):
                return False
    return True


def capped(tape, groups, span, mirror):
    caps = {}
    for a in GROUPS:
        seq = prepare(
            tape if a == "primary" else tape[19:], groups[a], span[a], mirror[a]
        )
        caps.update({(t, k): v["P"] for t, batch in seq for k, v in batch.items()})
    return caps


def replay(panel, old, cal, prior, span, mirror):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        pools = donors(g["groups"])
        caps = capped(tape, g["groups"], span[s], mirror[s])
        rows = plan(tape, s, pools, caps)
        settle_calls(rows, labels(g["windows"], cal), pools, cal)
        z = out[s] = {"checks": {"independent": False}}
        for a in GROUPS:
            part = [r for r in rows if r["city"] in g["groups"][a]]
            z[a] = inspect(part, tape, prior[s][a])
    for a in GROUPS:
        pair = dedup([r for z in out.values() for r in z[a]["ledger"]], "P")
        for z in out.values():
            q = z[a]
            q["paired"] = pair
            z["checks"][a] = qualifies(q)
    return out
