"""Paired same-week primary and secondary housing demand, with city permutations."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256
from itertools import permutations
from math import prod

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_reversal_metrics import paired
from .city_rise_diagnostics import joint_summary
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .city_volume_chain import chains, facts
from .city_weekly_turnover import CITIES, FIELDS, calendar
from .run_city_cycle_stress import join
from .run_city_newhome_flow import base, focus, visible
from .run_city_peer_consensus import checked
from .run_city_regime import _verified
from .run_city_rise_allocation import pack
from .run_city_volume_chain import TABLE, TABLE_SHA
from .run_city_weekly_turnover import DOCS, SOURCE, SOURCE_SHA

PROTOCOL = DOCS / "CITY_RESALE_MIX_PROTOCOL_20261213.md"
PROTOCOL_SHA = "75aaf0432abfb8c4cb19718707b31ff466039e69beb89aef747f7f855aa601bd"


def matched(new: dict) -> dict:
    raw = _verified(TABLE, TABLE_SHA)
    resale = calendar(_verified(SOURCE, SOURCE_SHA))
    chains(raw, resale)
    weeks = {
        r["url"].split("_")[1]: r
        for r in facts(raw, FIELDS[:7] + ("vendor", "week_end"), CITIES)
    }
    result = {}
    for month, a in resale.items():
        b = new[month]
        week = weeks[a["code"]]
        day = date.fromisoformat(month + "-12")
        if any(a[k] != b[k] for k in ("public", "taken", "code")) or week["end"] >= day:
            raise ValueError("unmatched weekly clocks")
        if (day - week["end"]).days <= 14:
            result[month] = {
                **a,
                "cities": {k: (a["cities"][k], b["cities"][k]) for k in CITIES},
            }
    return result


def signals(d: float, resale: dict, new: dict, slow: bool) -> dict:
    split = resale["week"] * d < 0 and new["week"] * d >= 0
    year = (resale["year"] - new["year"]) * d < 0
    return {"B": split and year and slow, "M": split and slow, "N": split and year}


def project(cal: Calendar, w: dict, reports: dict) -> dict:
    t = date.fromisoformat(w["origin"])
    if t.day != 12 or visible(reports, t, "taken"):
        raise ValueError("review mix clock")
    data = visible(reports, t, "public")
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-5, 1)]
    cells = {}
    for k, c in w["cities"].items():
        f = c["forecast_pct"]
        pct = {a: f[a] for a in "UQTDZ"}
        pct.update(dict.fromkeys("BMNX", f["B"]))
        d = pct["D"]
        resale, new = data.get(k, (None, None))
        slow = False
        if resale and new and d == f["Z"] == f["B"] and direction(d):
            if any(str(cal[i][0]) > w["issued_on"] for i in months):
                raise ValueError("late resale trend")
            ticks = [round(cal[i][1][k] * 10) for i in months]
            slow = (prod(ticks[3:]) - prod(ticks[:3])) * d < 0
            for key, yes in signals(d, resale, new, slow).items():
                if yes:
                    pct[key] = -d / 2
        cells[k] = {
            "ranks": {},
            "now": resale,
            "old": new,
            "slow": slow,
            "forecast_pct": pct,
            "forecast_sign": {a: direction(v) for a, v in pct.items()},
        }
    return {**{k: w[k] for k in DATES}, "cities": cells}


def audit(ws: list[dict]) -> dict:
    events = []
    due: dict[str, date] = {}
    first = []
    complete = 0
    for w in ws:
        t = date.fromisoformat(w["origin"])
        cells = {k: w["cities"][k] for k in CITIES}
        full = all(c["now"] and c["old"] for c in cells.values())
        complete += int(full)
        for k, c in cells.items():
            f = c["forecast_sign"]
            if f["B"] != f["X"] and (k not in due or t >= due[k]):
                first.append(c)
                due[k] = add_months(t, 6)
            if full and c["slow"]:
                delta = 1 if f["D"] != c["observed_sign"] else -1
                events.append(
                    (
                        k,
                        delta,
                        {
                            j
                            for j in CITIES
                            if signals(f["D"], c["now"], cells[j]["old"], True)["B"]
                        },
                    )
                )

    def net(perm: tuple[str, ...]) -> int:
        by_city = dict(zip(CITIES, perm, strict=True))
        return sum(delta for k, delta, allowed in events if by_city[k] in allowed)

    values = Counter(
        net(p)
        for p in permutations(CITIES)
        if all(a != b for a, b in zip(CITIES, p, strict=True))
    )
    return {
        "first": paired(first, "B", "X"),
        "complete": complete,
        "original": net(CITIES),
        "permutations": dict(values),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, prices, prior, new = base()
    data = matched(new)
    for module in ("run_city_resale_mix", "city_volume_chain", "run_city_volume_chain"):
        path = f"scripts/analysis/{module}.py"
        meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(prices[name], w, data) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = pack(rows, p[stage])
        common = join(proxy, stage)
        six = focus(common, set(CITIES))
        six["resale"] = six.pop("available")
        joint[stage] = {
            **joint_summary(proxy, stage),
            "six": six,
            "audit": audit(common[-52:-4]),
        }
        # The shared focus scorer expects two inputs named now/old. Here both
        # belong to the same week, so identify their markets in the receipt.
        for panel in proxy.values():
            for w in panel[stage]["windows"]:
                for c in w["cities"].values():
                    c["resale"] = c.pop("now")
                    c["newhome"] = c.pop("old")
    results = checked(proxy, joint)
    for stage, h in joint.items():
        g = h["six"]
        b, x = g["scores"]["B"], g["scores"]["X"]
        results[stage + "_six"] = (
            b["hits"] >= x["hits"] + int(stage == "initial")
            and b["directional_n"] >= x["directional_n"]
            and b["mae_pp"] <= x["mae_pp"] + EPSILON_PP
            and all(g["by_truth"][s]["B-X"]["net"] >= 0 for s in ("-1", "1"))
        )
    g = joint["initial"]["six"]
    results["six_years"] = all(v["B-X"] > 0 for v in g["omit_year"].values())
    results["six_blocks"] = all(
        v["B-X"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {
        **meta,
        "kind": "resale_mix_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "chain_sha256": TABLE_SHA,
        "publication_proxy": proxy,
        "joint": joint,
        "checks": results,
        "passed": all(results.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
