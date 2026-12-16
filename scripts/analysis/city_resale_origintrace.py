"""Trace sign changes through fixed, dated decisions, never through past payoffs."""

from collections import Counter
from datetime import date
from itertools import pairwise
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_edgeecho import match, targets
from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_tailout import sample
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def stages(n, u, bridge, zone, sale, leader):
    if bridge not in (None, "veto", "both", "wave", "fresh"):
        raise ValueError("unknown bridge")
    x = -u if bridge and bridge != "veto" else u
    if zone and x != 1:
        raise ValueError("unexpected regional correction")
    z = -x if zone else x
    b = z
    if sale:
        if direction(sale["j"]) != z:
            raise ValueError("sales anchor drift")
        b = direction(sale["forecast"]["B"])
    if leader and b != -1:
        raise ValueError("unexpected annual correction")
    return {"N": n, "U": u, "X": x, "Z": z, "B": b, "L": -b if leader else b}


def trace(old, new):
    if old["N"] != new["N"] or old["L"] * new["L"] != -1 or old["A"] * new["A"] != -1:
        return None
    diff = "".join(a for a in "NUXZBL" if new[a] != old[a])
    last = [b for a, b in pairwise("NUXZBL") if a not in diff and b in diff][-1]
    direct = old["A"] == old["L"] and new["A"] == new["L"]
    active = last in "XZ"
    flags = (
        ("P" if active and direct else "")
        + ("B" if active else "")
        + "C"
        + ("D" if last == "U" else "")
    )
    return {
        "first": diff[0],
        "last": last,
        "difference": diff,
        "actions": flags,
        "direct": direct,
    }


def paths(panel, name, study, layers):
    u, x, z, b, l = layers
    anchor = u[study]["results" if name == "joint" else "transfer"][name]
    base = anchor["all"]["audit"]["ledger"]
    moves = (
        x["revision"]["results"][name]["all"]["audit"]["ledger"]
        if study == "revision"
        else []
    )
    zone = z[study]["results"][name]["all"]["audit"]["ledger"]
    sale = b[study]["results"][name]["ledger"]
    leader = l[study]["results"][name]["ledger"]
    bridges = {(t, k): src for t, k, src in moves}
    zones = {(r[3], r[2]): r for r in zone}
    sales = {(r["origin"], r["city"]): r for r in sale}
    leaders = {(r["origin"], r["city"]): r for r in leader}
    if any(
        len(i) != len(j)
        for i, j in ((bridges, moves), (zones, zone), (sales, sale), (leaders, leader))
    ):
        raise ValueError("duplicate intervention")
    result = {}
    hits = Counter()
    for (t, cells), w in zip(base, panel["windows"][19:], strict=True):
        if w["origin"] != t or set(panel["groups"][name]) != cells.keys():
            raise ValueError("misaligned trajectory")
        for k, (n, a) in cells.items():
            key = (t, k)
            c = w["cities"][k]
            f = c["forecast_sign"]
            src = bridges.pop(key, None)
            region = zones.pop(key, None)
            report = sales.pop(key, None)
            annual = leaders.pop(key, None)
            if (report and report["issued"] != w["issued_on"]) or (
                region and region[0] != w["issued_on"]
            ):
                raise ValueError("wrong release date")
            v = stages(
                direction(n),
                direction(a),
                src,
                bool(region),
                report,
                bool(annual and "L" in annual["flags"]),
            )
            if n != c["forecast_pct"]["N"] or v["L"] != f["L"]:
                raise ValueError("different N or L")
            hits.update(j for j, val in v.items() if val == c["observed_sign"])
            result[key] = dict(v, J=f["J"], A=f["A"], bridge=src)
    if bridges or zones or sales or leaders:
        raise ValueError("unused trajectory changes")
    expected = {"U": anchor["all"]["scores"]["A"]}
    for key, source, arm in (
        ("X", z, "X"),
        ("Z", z, "J"),
        ("B", b, "B"),
        ("L", l, "L"),
    ):
        expected[key] = source[study]["results"][name]["all"]["scores"][arm]
    if any(hits[a] != r["hits"] for a, r in expected.items()):
        raise ValueError("unmatched path totals")
    return result, dict(hits)


def apply(c, info):
    f = {a: c["forecast_pct"][a] for a in "NLJA"}
    f.update(
        {a: -f["A"] / 2 if info and a in info["actions"] else f["A"] for a in "PBCD"}
    )
    signs = {a: direction(v) for a, v in f.items()}
    if any(bool(signs[a]) != bool(signs["A"]) for a in "PBCD"):
        raise ValueError("changed coverage")
    return {
        **{a: c[a] for a in ("observed_pct", "observed_sign", "rank")},
        "forecast_pct": f,
        "forecast_sign": signs,
        "event": info,
    }


def replay(panel, cal, stage, indices):
    tape = []
    for i, w in enumerate(panel[stage]["windows"]):
        history(cal, w, 2 if stage == "initial" else 1)
        use = stage == "initial" and i > 19
        if use:
            prev = panel["revision"]["windows"][i - 1]
            match(w, prev)
        cells = {}
        for k, c in w["cities"].items():
            info = None
            if use:
                old = indices["revision"][prev["origin"], k]
                new = indices["initial"][w["origin"], k]
                info = trace(old, new)
                if info:
                    info.update(old=old, new=new)
            cells[k] = apply(c, info)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    return tape


def clean(t):
    return not any(
        a <= t[:7] <= b
        for a, b in (
            ("2013-08", "2015-05"),
            ("2017-08", "2019-05"),
            ("2020-08", "2022-05"),
            ("2022-12", "2024-01"),
        )
    )


def record(w, k, cal):
    t = date.fromisoformat(w["origin"]).replace(day=1)
    ticks = [cal[add_months(t, j)][1][k] for j in range(7)]
    old, shared, now = targets(ticks)
    c = w["cities"][k]
    f = c["forecast_pct"]["A"]
    h = direction(f)
    y = c["observed_pct"]
    if (
        now != c["observed_sign"]
        or abs((prod(ticks[1:]) - 10**18) / 10**16 - y) > 1e-10
    ):
        raise ValueError("different half-year")
    return dict(
        c["event"],
        origin=w["origin"],
        issued=w["issued_on"],
        city=k,
        h=h,
        net=-h * now,
        adverse=adverse(ticks[1:], h),
        delta=abs(-f / 2 - y) - abs(f - y),
        previous=old,
        shared=shared,
        current=now,
        exit_tick=ticks[0],
        entry_tick=ticks[-1],
    )


def audit(seq, keys, cal):
    rows = [record(w, k, cal) for w in seq for k in keys if w["cities"][k]["event"]]
    return {
        "ledger": rows,
        **{a: summarize(rows, a) for a in "PBCD"},
        "outside": sample(
            [w for w in seq if clean(w["origin"])],
            keys,
            [r for r in rows if clean(r["origin"])],
        ),
    }
