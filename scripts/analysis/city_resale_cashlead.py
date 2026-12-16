"""A province's report can warn before the local market slows. Never reset its age."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_resale_cashgeo import REGION
from .city_resale_cashplace import action
from .city_resale_cashshift import weaker
from .city_resale_firmflow import stress
from .city_resale_flatfill import history
from .city_resale_provinceflow import PROVINCE
from .city_resale_yearmean import update

AREAS = PROVINCE | REGION


def clocks(w):
    reports = {p: {**v, "current": w["firmflow"][p]} for p, v in w["cashshift"].items()}
    return reports | w["cashgeo"]


def advance(info, i, previous):
    current = info["current"]
    ready = current["state"] == "ok" and info.get("prior", {}).get("state") == "ok"
    if info["both"]:
        if not ready:
            raise ValueError("alarm without evidence")
        if previous is None or current["month"] > previous[0]:
            previous = (current["month"], i)
    if not ready or previous is None:
        return previous, {"ready": ready}
    month, start = previous
    if month > current["month"] or start > i:
        raise ValueError("report clock reversed")
    crossed = any(month < cut <= current["month"] for cut in ("2023-01", "2025-01"))
    return previous, {
        "ready": True,
        "month": month,
        "age": i - start,
        "active": not crossed and 1 <= i - start <= 3,
    }


def merge(old, qualifies, info, new):
    act = not old and qualifies and info.get("active", False)
    branches = (
        old or act,
        old,
        old or (act and info["age"] == 3),
        old or (act and new),
        old or (act and not new),
    )
    return "".join(a for a, f in zip("PABCD", branches, strict=True) if f)


def replay(seq, cal, prices, lag):
    tape = []
    state: dict[str, tuple | None] = {}
    for i, w in enumerate(seq):
        end = history(cal, w, lag)[-1]
        if i and add_months(
            date.fromisoformat(seq[i - 1]["origin"]), 1
        ) != date.fromisoformat(w["origin"]):
            raise ValueError("nonconsecutive origin")
        meta = {}
        for p, r in clocks(w).items():
            state[p], meta[p] = advance(r, i, state.get(p))
        sheet = prices[w["reference_month"]]
        months = [add_months(end, j) for j in range(-5, 1)]
        at = w["issued_on"]
        if sheet["public_by_day"] > at:
            raise ValueError("premature price")
        cells = {}
        for k, c in w["cities"].items():
            old = "P" in c["flags"]
            info = meta[AREAS[k]] if k in AREAS else {"ready": False}
            eligible = info["ready"] and not old and c["forecast_sign"]["J"] > 0
            local = False
            if eligible and min(sheet["ticks"]["resale"][k][:2]) > 1000:
                if any(str(cal[m][0]) > at for m in months):
                    raise ValueError("unavailable price quarter")
                local = weaker([cal[m][1][k] for m in months])
            r = update(c, merge(old, local, info, k in REGION))
            if r["forecast_pct"]["A"] != c["forecast_pct"]["P"]:
                raise ValueError("changed parent")
            cells[k] = {**r, "eligible": eligible, "local": local}
        tape.append({**w, "cashlead": meta, "cities": cells})
    return tape


def stats(rows):
    by_area: Counter[str] = Counter()
    for r in rows:
        by_area[r["province"]] += r["net"]
    return {
        **stress(rows),
        "by_province": dict(by_area),
        "drop_one": by_area.total() - max([0, *by_area.values()]),
        "rescued": sum(r["net"] > 0 for r in rows),
        "lost": sum(r["net"] < 0 for r in rows),
    }


def audit(seq, keys, cal):
    rows = []
    scope: dict[str, Counter] = {p: Counter() for p in set(AREAS.values())}
    for w in seq:
        for k in keys:
            if k not in AREAS:
                continue
            p = AREAS[k]
            c = w["cities"][k]
            f = c["forecast_pct"]
            r = scope[p]
            meta = w["cashlead"][p]
            r["ready"] += int(meta["ready"])
            r["eligible"] += int(c["eligible"])
            r["local"] += int(c["local"])
            r["local_misses"] += int(c["local"] and c["observed_sign"] < 0)
            if f["P"] == f["A"]:
                continue
            if not c["local"] or not f["A"] == f["J"] > 0:
                raise ValueError("not incremental")
            r["acted"] += 1
            r["rescued"] += int(c["observed_sign"] < 0)
            rows.append(
                {
                    **action(w, k, cal),
                    "province": p,
                    "month": meta["month"],
                    "age": meta["age"],
                    "flags": c["flags"],
                    "incremental": True,
                }
            )
    return {
        "ledger": rows,
        "scope": {p: dict(scope[p]) for p in sorted(scope)},
        **{a: stats([r for r in rows if a in r["flags"]]) for a in "PBCD"},
    }
