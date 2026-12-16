"""Market contraction before local slowdown: separate discovery and replication."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_ninepulse import adjacent
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def trend(reports, issued):
    seq = [r for r in reports if "week" in r and r["by"] < issued]
    if (
        not seq
        or (date.fromisoformat(issued) - date.fromisoformat(seq[-1]["day"])).days > 14
    ):
        return None
    batch = [seq[-1]]
    for r in reversed(seq[-4:-1]):
        if r["cities"] != batch[0]["cities"] or not adjacent(r, batch[0]):
            break
        batch.insert(0, r)
    rates = [r["yoy"] for r in batch] + [r["previous"] for r in batch[1:]]
    return {
        "ids": [r["id"] for r in batch],
        "cities": batch[0]["cities"],
        "sign": (int(min(rates) > 0) - int(max(rates) < 0)) if len(batch) == 4 else 0,
    }


def broad(ticks, groups):
    signs = []
    for group in ("joint", "market16"):
        values = [prod(ticks[k][-3:]) - 10**9 for k in groups[group]]
        up = sum(v > 0 for v in values) > len(values) // 2
        down = sum(v < 0 for v in values) > len(values) // 2
        signs.append(int(up) - int(down))
    return signs


def flags(breadth, volume, h, path):
    if volume == -1 and h == 1:
        slow = prod(path[-3:]) < prod(path[:3])
        return ("P" if breadth == [1, 1] else "") + ("B" if slow else "") + "C"
    if volume == 1 and h == -1 and breadth == [-1, -1]:
        return "D"
    return ""


def replay(g, stage, cal, reports):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        at = w["issued_on"]
        info = trend(reports, at)
        rows = {}
        if info and len(info["ids"]) == 4:
            months = [add_months(m, i) for i in range(-5, 1)]
            if any(str(cal[q][0]) > at for q in months):
                raise ValueError("unpublished price")
            ticks = {k: [cal[q][1][k] for q in months] for k in w["cities"]}
            info["breadth"] = broad(ticks, g["groups"])
            for k, c in w["cities"].items():
                h = direction(c["forecast_pct"]["A"])
                mask = flags(info["breadth"], info["sign"], h, ticks[k])
                if mask:
                    rows[k] = {**info, "actions": mask}
        cells = {k: apply(c, rows.get(k)) for k, c in w["cities"].items()}
        tape.append(
            {**{x: w[x] for x in CLOCK}, "cities": cells, "rows": rows, "wave": info}
        )
    return tape


def breakdown(windows, keys):
    stats = {}
    for w in windows:
        if not w["wave"] or "breadth" not in w["wave"]:
            continue
        cs = [w["cities"][k] for k in keys]
        bull = [c for c in cs if c["forecast_sign"]["A"] == 1]
        made = [c for c in bull if c["forecast_sign"]["P"] == -1]

        def delta(c):
            y = c["observed_pct"]
            f = c["forecast_pct"]
            return abs(y - f["P"]) - abs(y - f["A"])

        stats[w["origin"]] = {
            "bull": len(bull),
            "recover": sum(c["observed_sign"] == -1 for c in bull),
            "n": len(made),
            "net": -sum(c["observed_sign"] for c in made),
            "delta": sum(delta(c) for c in made),
        }
    triggered = [v for v in stats.values() if v["n"]]
    net = sum(v["net"] for v in triggered)
    return {
        "months": stats,
        "n": sum(v["n"] for v in triggered),
        "net": net,
        "drop": net - max((v["net"] for v in triggered), default=0),
        "delta": sum(v["delta"] for v in triggered),
    }


def audit(z, tape, old):
    z["waves"] = {w["origin"]: w["wave"] for w in tape if w["wave"]}
    early = {
        t: {k for k, r in rows.items() if "P" in r["actions"]}
        for t, rows in old["rows"].items()
    }
    reference = {t: v for t, v in early.items() if v}
    for key, v in z["signal"].items():
        for name, late in (("early", False), ("late", True)):
            windows = [w for w in tape if (w["origin"][:4] >= "2022") == late]
            v[name] = breakdown(windows, z["groups"][key])
        q = v["late"]
        z["checks"]["transfer_" + key] = (
            min(q["net"], q["drop"]) > 0 and q["delta"] <= 0
        )
    actual = {
        t: {k for k, r in rows.items() if "B" in r["actions"]}
        for t, rows in z["rows"].items()
        if t[:4] < "2022"
    }
    if {t: v for t, v in actual.items() if v} != reference:
        raise ValueError("local slowdown comparison changed")
