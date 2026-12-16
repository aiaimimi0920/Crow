"""Source and label sensitivity for the duplicated September 2015 resale table."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from math import isclose

from .city_barometer import BASKET
from .city_direction import direction
from .city_direction_metrics import scores
from .city_newhome_dual_source import EN, NAMES, PANEL, tick
from .city_pmi_once import STAGES, local_panel
from .city_pmi_return import market
from .run_city_cycle_stress import join

SEP = date(2015, 9, 1)
KEYS = set(PANEL) | set(BASKET)


def values(rows, names, grouped):
    width = 10 if grouped else 4
    out = {}
    for row in rows:
        if len(row) != (10 if grouped else 8):
            raise ValueError("unexpected table width")
        for i in range(0, len(row), width):
            k = names.get(row[i])
            if k not in KEYS:
                continue
            if k in out:
                raise ValueError("duplicate city")
            out[k] = [tick(row[i + j]) for j in range(1, width) if j % 3]
    if out.keys() != KEYS:
        raise ValueError("incomplete research sample")
    return out


def compare(cn, en):
    if (
        "2015年9月份70个大中城市住宅销售价格变动情况2015/10/23" not in cn.text
        or "CitiesinSeptember2015" not in en.text
    ):
        raise ValueError("wrong reference month")
    result = {}
    for i, number in enumerate(("II", "III", "IV", "V"), 1):
        a = cn.tables[i][1]
        b = en.tables[i][1]
        grouped = i > 2
        n = 3 if grouped else 2
        label = "新建商品住宅" if i % 2 else "二手住宅"
        title = (
            f"表{i + 1}：2015年9月70个大中城市{label}"
            + ("分类" if grouped else "")
            + "价格指数"
        )
        if (
            a != cn.tables[i + 5][1]
            or a[0] != [title]
            or a[2] != ["环比", "同比", "定基"] * n
            or a[3] != ["上月=100", "去年同月=100", "2010年=100"] * n
            or b[1] != ["Table" + number]
            or b[3] != ["M/M", "Y/Y", "FixedBase"] * n
        ):
            raise ValueError("table copies, header or units disagree")
        actual = values(a[4:], {k: k for k in KEYS}, grouped)
        old = values(b[5 : 40 if not grouped else 75], {**EN, **NAMES}, grouped)
        result[number] = {
            "cities_changed": sum(actual[k] != old[k] for k in KEYS),
            "columns_changed": [
                sum(actual[k][j] != old[k][j] for k in KEYS)
                for j in range(len(next(iter(old.values()))))
            ],
        }
        if number == "III":
            result[number]["changes"] = {
                k: {"old": old[k], "cn": actual[k]} for k in sorted(KEYS)
            }
    return result


def conflict(a, b, c, d):
    return any(
        (2 * x - 1) * (2 * y - 1) > (2 * z + 1) * (2 * w + 1)
        for x, y, z, w in ((a, b, c, d), (c, d, a, b))
    )


def scan(cal):
    seen = defaultdict(list)
    flags = {}
    dates = sorted(cal)
    for i, m in enumerate(dates):
        current = cal[m]["ticks"]
        key = tuple((k, *current[k][:2]) for k in sorted(current))
        seen[key].append(str(m)[:7])
        if i >= 12:
            prev, year = (cal[dates[i - lag]]["ticks"] for lag in (1, 12))
            bad = [
                k
                for k in sorted(current)
                if conflict(current[k][0], prev[k][1], current[k][1], year[k][0])
            ]
            if bad:
                flags[str(m)[:7]] = bad
    return {
        "duplicates": [v for v in seen.values() if len(v) > 1],
        "unresolved": flags,
        "n": sum(map(len, flags.values())),
    }


def repair(cal, changes):
    old = cal[SEP]
    if old["public_by_day"] != "2015-10-23":
        raise ValueError("changed publication clock")
    quotes = {}
    for k, row in old["ticks"].items():
        if (
            row[:2] != changes[k]["old"]
            or row[:2] != cal[date(2015, 6, 1)]["ticks"][k][:2]
        ):
            raise ValueError("not the pinned duplicate")
        quotes[k] = changes[k]["cn"] + row[2:]
    return {**cal, SEP: {**old, "ticks": quotes}}


def effect(rows, corrected, ref, rerun):
    old = []
    revised = []
    changes = []
    for w in rows:
        t = w["origin"]
        for k, c in w["cities"].items():
            v = corrected[t][k]
            n = c["forecast_pct"]["N"]
            q = v["forecast_pct"]["N"] if rerun else n
            y = v["observed_pct"]
            old.append({**c, "forecast_sign": {"N": direction(n)}})
            revised.append(
                {
                    "observed_pct": y,
                    "observed_sign": direction(y),
                    "forecast_pct": {"N": n, "Q": q},
                    "forecast_sign": {"N": direction(n), "Q": direction(q)},
                }
            )
            label = not isclose(y, c["observed_pct"], abs_tol=1e-10, rel_tol=0)
            pred = not isclose(n, q, abs_tol=1e-10, rel_tol=0)
            if label and not "2015-03" <= t[:7] <= "2015-08":
                raise ValueError("unrelated label changed")
            if label or pred:
                changes.append(
                    (
                        t,
                        label,
                        c["observed_sign"] != direction(y),
                        pred,
                        direction(n) != direction(q),
                    )
                )
    baseline = scores(old, "N")
    if baseline != ref["all"]["scores"]["N"]:
        raise ValueError("baseline changed")
    result = {
        "original": baseline,
        "labels_only": scores(revised, "N"),
        "target_changes": sum(r[1] for r in changes),
        "target_sign_changes": sum(r[2] for r in changes),
    }
    if rerun:
        result.update(
            rebuilt=scores(revised, "Q"),
            forecast_changes=sum(r[3] for r in changes),
            forecast_sign_changes=sum(r[4] for r in changes),
            changed_origins=sorted({r[0] for r in changes if r[3]}),
        )
    return result


def study(proxy, old, new, prior):
    results = {s: {} for s in STAGES}
    for i, family in enumerate(("market52", "market16")):

        def make(books, i=i):
            return market(local_panel(proxy["primary"], books[i]), books[1 - i])[
                "primary"
            ]

        before, after = make(old), make(new)
        for s in STAGES:
            lookup = {w["origin"]: w["cities"] for w in after[s]["windows"]}
            results[s][family] = effect(
                before[s]["windows"], lookup, prior[s]["transfer"][family], True
            )
            if i == 0:
                for name in ("primary", "external", "joint"):
                    rows = (
                        join(proxy, s) if name == "joint" else proxy[name][s]["windows"]
                    )
                    full = {**{w["origin"]: w["cities"] for w in rows}, **lookup}
                    results[s][name] = effect(
                        rows, full, prior[s]["results"][name], False
                    )
    return results
