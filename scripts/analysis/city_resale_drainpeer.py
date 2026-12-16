"""Same-edition leave-one-out volume comparisons. No city-price labels in peers."""

import json
from statistics import median

from src.analysis.six_month.__main__ import ROOT

from .city_resale_cashplace import action
from .city_resale_drainpair import weekly
from .city_resale_drainshock import reports
from .city_resale_firmflow import stress
from .city_resale_flatfill import history
from .city_resale_yearmean import update
from .run_city_regime import _verified
from .run_city_resale_monthly import SOURCE, SOURCE_SHA, parse


def peers(doc):
    groups = doc["publication_proxy"]["initial"]["groups"]
    allowed = set(groups["joint"]) | set(groups["market16"])
    data = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    monthly, _ = parse(data, allowed)
    out = {}
    for r in data:
        if not r["created"] or r["status"] != "matched":
            continue
        rows = monthly[r["month"]]["cities"]
        out[r["id"]] = {k: [v["mom"], v["yoy"]] for k, v in rows.items()}
    for z in weekly(doc):
        out[z["code"]] = {
            k: v[3:] for k, v in z["daily"].items() if None not in v[2:] and v[2] > 0
        }
    for z in reports(doc):
        out[z["code"]] = z["demand"]
    if any(not rows.keys() <= allowed for rows in out.values()):
        raise ValueError("outside comparison panel")
    return out


def compare(rows, k, used):
    if rows[k] != used:
        raise ValueError("wrong volume edition")
    others = [v for city, v in rows.items() if city != k]
    info = {"others": len(others), "behind": False, "isolated": False}
    if len(others) < 4:
        return info
    center = [median(v) for v in zip(*others, strict=True)]
    behind = all(a + 1 < b for a, b in zip(used, center, strict=True))
    return dict(
        info, center=center, behind=behind, isolated=behind and max(center) > 0.5
    )


def decision(w, k, shock, lookup):
    if not shock or not shock["alarm"]:
        return None
    src = shock["source"]
    report = w[src]
    code = report["id"] if src == "drain_month" else report["codes"][1]
    result = compare(lookup[code], k, report["cities"][k]["used"])
    acts = ("P" if result["isolated"] else "") + ("B" if result["behind"] else "")
    if shock["severe"] and result["behind"]:
        acts += "D"
    return dict(result, actions=acts, code=code, source=src)


def apply(c, info):
    f = c["forecast_pct"]
    flags = "PABCD" if f["A"] != f["J"] else ""
    if info:
        if flags or f["J"] <= 0:
            raise ValueError("unexpected base change")
        flags = info["actions"]
    r = update(c, flags)
    if info:
        r["forecast_pct"]["C"] = f["J"] / 2
    if (
        r["forecast_pct"]["A"] != f["A"]
        or r["forecast_sign"]["C"] != c["forecast_sign"]["A"]
    ):
        raise ValueError("sign drift")
    return dict(r, drain_peer=info)


def replay(seq, cal, lag, lookup):
    tape = []
    for w in seq:
        history(cal, w, lag)
        cells = {}
        for k, c in w["cities"].items():
            info = decision(w, k, c["shock"], lookup)
            f = c["forecast_pct"]
            if bool(info) != (f["C"] != f["A"]):
                raise ValueError("different alert set")
            cells[k] = apply(c, info)
        tape.append({**w, "cities": cells})
    return tape


def summarize(rows, arm):
    if arm == "C":
        return {
            "net": 0,
            "n": 0,
            "attenuated": len(rows),
            "delta": sum(r["attenuation"] for r in rows),
        }
    moves = [r for r in rows if arm in r["actions"]]
    return {
        **stress(moves),
        "rescued": sum(r["net"] == 1 for r in moves),
        "lost": sum(r["net"] == -1 for r in moves),
        "without_beijing": sum(r["net"] for r in moves if r["city"] != "北京"),
        "without_2017": sum(
            r["net"] for r in moves if not r["origin"].startswith("2017")
        ),
    }


def audit(seq, keys, cal):
    rows = []
    for w in seq:
        for k in keys:
            c = w["cities"][k]
            z = c["drain_peer"]
            if not z:
                continue
            y = c["observed_pct"]
            f = c["forecast_pct"]["A"]
            rows.append(
                {
                    **action(w, k, cal),
                    **z,
                    "province": z["source"],
                    "month": z["code"],
                    "attenuation": abs(y - f / 2) - abs(y - f),
                }
            )
    return {"ledger": rows, **{a: summarize(rows, a) for a in "PBCD"}}
