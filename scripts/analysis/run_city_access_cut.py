"""Non-resident purchase eligibility for a fixed first resale home in three cities."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from urllib.parse import urlsplit

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_funds_downside import summarize
from .run_city_inventory_brake import frozen
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_ACCESS_CUT_PROTOCOL_20261213.md"
PROTOCOL_SHA = "80a8f1f2f11f2a917d46f8eb6f48ace3df0da70ae2f9f43f1332b365969ddcd3"
PARENT = OUTPUT_ROOT / "city-pace-partition-20261213-v1.json"
PARENT_SHA = "31ed063d9b92adde0c317d90e32c7ae7e111c7e857ee3a6c0ec35568a0037385"


CAT = ROOT / "docs/analysis/six-month/CITY_ACCESS_CUT_SOURCES_20261213.csv"
CAT_SHA = "dcb5cf11716f6ab38752c7fdd2313dfaccd3d2717a007066e265b29a57e44973"
ZONES = {
    "北京": ("五环内", "beijing.gov.cn"),
    "深圳": ("福田区", "sz.gov.cn"),
    "广州": ("越秀区", "gz.gov.cn"),
}


def first_origin(published: date, effective: date) -> date:
    visible = max(published + timedelta(days=1), effective)
    origin = visible.replace(day=12)
    return origin if visible <= origin else add_months(origin, 1)


def schedule(rows: list[dict]) -> dict:
    result: dict = {}
    levels: dict[str, tuple[date, int]] = {}
    for row in rows:
        k = row["city"]
        zone, domain = ZONES[k]
        reviewed = datetime.fromisoformat(row["reviewed_utc"])
        dated = date.fromisoformat(row["published"])
        start = date.fromisoformat(row["effective"])
        level = int(row["months"])
        kind = row["kind"]
        if (
            reviewed.utcoffset() != timedelta()
            or row["zone"] != zone
            or not row["clause"]
            or not row["commencement"]
        ):
            raise ValueError("unverified policy scope")
        if bool(row["confirmation"]) != bool(row["confirmed_on"]):
            raise ValueError("missing confirmation date")
        for url in [row["url"]] + (
            [row["confirmation"]] if row["confirmation"] else []
        ):
            u = urlsplit(url)
            if (
                u.scheme != "https"
                or not u.netloc.endswith("." + domain)
                or "@" in u.netloc
            ):
                raise ValueError("wrong government host")
        if row["confirmed_on"]:
            dated = max(dated, date.fromisoformat(row["confirmed_on"]))
        if (
            max(start, dated)
            >= reviewed.astimezone(timezone(timedelta(hours=8))).date()
            or level < 0
        ):
            raise ValueError("invalid review clock or eligibility")
        if k not in levels:
            if kind != "base":
                raise ValueError("missing anchor")
            levels[k] = (start, level)
            continue
        prev, old = levels[k]
        if start <= prev or level > old or kind != ("cut" if level < old else "other"):
            raise ValueError("inconsistent policy change")
        levels[k] = (start, level)
        origin = first_origin(dated, start)
        for j in range(3):
            key = (str(add_months(origin, j)), k)
            if key in result:
                raise ValueError("overlapping policy windows")
            result[key] = {
                "effective": str(start),
                "kind": kind,
                "step": j + 1,
                "months_cut": old - level,
            }
    return result


def decide(f: dict, old: dict, event: dict | None) -> dict:
    x = f["B"]
    prior = old["B"] != x
    if (
        old["X"] != x
        or any(old[j] != f[j] for j in "UQTDZ")
        or (prior and (old["B"] != -x / 2 or x <= 0 or x != f["Z"] or x != f["D"]))
    ):
        raise ValueError("changed partition forecast")
    eligible = not prior and direction(x) < 0 and x == f["Z"] == f["D"]
    kind = event["kind"] if event and eligible else None
    return forecast(
        f,
        (prior or kind == "cut", prior or kind == "other", prior),
        event=event,
        eligible=eligible,
    )


def focus(ws: list[dict]) -> dict:
    table: dict[str, list[dict]] = {}
    cut = []
    control = []
    for w in ws:
        for k in ZONES:
            c = w["cities"][k]
            r = c["event"]
            if not r:
                continue
            table.setdefault(k + r["effective"], []).append(c)
            if r["kind"] != "cut":
                continue
            cut.append((k, c))
            for a in ZONES:
                peer = w["cities"][a]
                if a == k or (peer["event"] and peer["event"]["kind"] == "cut"):
                    continue
                control.append((c, peer))

    def subset(group: list[dict]) -> dict:
        return {key: paired(group, key, "N") for key in "BM"}

    def net(c: dict) -> int:
        return c["observed_sign"] if c["eligible"] else 0

    return {
        **summarize(ws),
        "by_event": {k: subset(v) for k, v in table.items()},
        "by_city": {
            city: subset([c for name, c in cut if city == name]) for city in ZONES
        },
        "first_origin": subset([c for _, c in cut if c["event"]["step"] == 1]),
        "non_beijing": subset([c for k, c in cut if k != "北京"]),
        "no_common": subset(
            [
                c
                for _, c in cut
                if c["event"]["effective"] not in ("2024-09-30", "2024-10-01")
            ]
        ),
        "placebo": {
            "pairs": len(control),
            "own": sum(net(c) for c, _ in control),
            "other": sum(net(c) for _, c in control),
            "both_eligible": [
                [net(c), net(a)] for c, a in control if c["eligible"] and a["eligible"]
            ],
        },
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    old = frozen(parent)
    rows = list(
        csv.DictReader(_verified(CAT, CAT_SHA).decode().splitlines(), strict=True)
    )
    policy = schedule(rows)
    acquired = min(row["reviewed_utc"] for row in rows)
    if len(policy) != 36 or sum(v["kind"] == "cut" for v in policy.values()) != 21:
        raise ValueError("changed calendar")

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"],
            parent["inventory_available_at"][:10],
            acquired[:10],
        ):
            raise ValueError("review acquisition clock")
        return {
            k: decide(c["forecast_pct"], old[t, issued, m, k], policy.get((t, k)))
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_access_cut", rule, focus)
    events(doc)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    doc["access_sha256"] = CAT_SHA
    doc["access_reviewed_utc"] = acquired
    for key in ("inventory_available_at", "credit_first_available_day"):
        doc[key] = parent[key]
    for group in ("non_beijing", "no_common"):
        doc["checks"][group] = doc["joint"]["initial"]["focus"][group]["B"]["net"] > 0
    return gates(doc)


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
