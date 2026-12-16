"""Does a fund ratio corroborate the volume warning outside the known episode?"""

from .city_resale_ninebreadth import timing
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def flags(wave, fund):
    if not wave or not wave["price"]:
        return ""
    d = wave["down"]
    q = fund is not None and fund["q"] < 0
    c = q and fund["change"] is not None and fund["change"] < 0
    return "".join(
        a for a, yes in zip("PBCD", (c and d, q and d, c, d), strict=True) if yes
    )


def replay(g, volume, fund):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        report = volume["waves"].get(t)
        ratio = fund["signals"][t]["厦门"]
        actions = flags(report, ratio)
        if ("D" in actions) != bool(report and "B" in report["actions"]):
            raise ValueError("unmatched volume warning")
        rows = {
            k: {"actions": actions}
            for k, c in w["cities"].items()
            if actions and c["forecast_sign"]["A"] > 0
        }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
                "source": report["source"] if report else None,
                "actions": actions,
                "fund": ratio,
            }
        )
    return tape


def audit(tape, keys):
    months = {}
    for w in tape:
        if "D" not in w["actions"]:
            continue
        f = w["fund"]
        changed = [w["cities"][k] for k in keys if k in w["rows"]]
        months[w["origin"]] = {
            "source": w["source"],
            "available": f is not None and f["change"] is not None,
            "selected": "P" in w["actions"],
            "confirmed": "P" in w["actions"] and f["loan"] == f["fixed"] == -1,
            "count": len(changed),
            "net": -sum(c["observed_sign"] for c in changed),
        }
    out = {"months": months}
    for src in ("boc", "nine", "later", "all"):
        pool = {t: r for t, r in months.items() if src == "all" or r["source"] == src}
        gains = {t: r["net"] for t, r in pool.items() if r["selected"]}
        net = sum(gains.values())
        out[src] = {
            "net": net,
            "vs_volume": net - sum(r["net"] for r in pool.values()),
            "drop_best": net - max([0, *gains.values()]),
            "outside": sum(
                v for t, v in gains.items() if not "2021-01" <= t[:7] <= "2021-11"
            ),
            "confirmed": sum(r["net"] for r in pool.values() if r["confirmed"]),
            "eligible": sum(r["available"] for r in pool.values()),
            "timing": timing(
                [(r["selected"], r["net"]) for r in pool.values() if r["available"]]
            ),
        }
    return out
