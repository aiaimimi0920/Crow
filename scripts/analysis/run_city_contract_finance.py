"""Replay aligned contract and credit quarters against the frozen N benchmark."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import run_city_contract_transfer as contracts
from .city_calibration_panel import Calendar
from .city_contract_finance import evidence
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .run_city_buyer_funds import advance_gate
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_cashflow import SOURCE, SZ
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-local-cashflow-20261213-v1.json"
PARENT_SHA = "bb6f9ce92f6da40db597fc607b3af04d1e01cab8162307265348b35decbd7d67"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONTRACT_FINANCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "70110c089062dd8eb077220e688956c34163d7097c25090f1881c47c826a47b7"
TRANSFER_SHA = "b1470402d77bb16b704f1df038e32ea37ab7aa48e59624a0ce6de323f9dc93ff"
START = "2023-08-12"
MODES = ("B", "M", "volume", "finance", "total", "direct", "complete")


def decide(f: dict, old: dict, info: dict | None) -> dict:
    prior = old["forecast_pct"]
    n, x = prior["N"], f["B"]
    if prior["X"] != x or any(prior[j] != f[j] for j in "UQTDZ"):
        raise ValueError("changed history")
    eligible = old["eligible"]
    if eligible and not (n == x == f["D"] == f["Z"] and n < 0):
        raise ValueError("inconsistent consensus")
    votes = info["votes"] if info and eligible else {}
    out = forecast(
        f,
        (x != n or votes.get("B", False), x != n or votes.get("M", False), x != n),
        eligible=eligible,
        local=info,
    )
    if out["forecast_pct"]["N"] != n:
        raise ValueError("changed N")
    return out


def breakdown(ws: list[dict], city: str, shared: bool = False) -> dict:
    counts: Counter[str] = Counter()
    calls: dict[str, list] = {m: [] for m in MODES}
    blocks: list[int] = []
    last = -6
    for i, w in enumerate(ws):
        c = w["cities"][city]
        info = c["local"]
        votes = info["votes"]
        if shared and not all(
            w["cities"][j]["local"]["votes"]["paired"] for j in contracts.CITIES
        ):
            continue
        counts["rows"] += 1
        counts["contracts"] += int(info["units"] is not None)
        counts[info["loan"]["state"]] += 1
        counts["paired"] += int(votes["paired"])
        if not c["eligible"]:
            continue
        sign = c["observed_sign"]
        counts["eligible"] += 1
        if sign > 0:
            counts["missed"] += 1
            counts["paired_ceiling"] += int(votes["paired"])
            counts["volume_ceiling"] += int(votes.get("M", False))
        for mode in MODES:
            if votes.get(mode):
                calls[mode].append((w["origin"], sign))
        if votes.get("B"):
            if i - last >= 6:
                blocks.append(0)
            blocks[-1] += sign
            last = i
    return {
        "counts": dict(counts),
        "calls": calls,
        "net": {m: sum(y for _, y in rows) for m, rows in calls.items()},
        "drop_best": sum(blocks) - max([0, *blocks]),
    }


def focus(ws: list[dict]) -> dict:
    recent = [w for w in ws if w["origin"] >= START]
    return {
        **overview(ws),
        "local": {
            k: {
                "all": breakdown(recent, k),
                "earlier": breakdown(recent[:-5], k),
                "shared": breakdown(recent, k, True),
            }
            for k in contracts.CITIES
        },
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    sources = {
        contracts.BEIJING: contracts.BJ_SHA,
        contracts.SHENZHEN: contracts.SZ_SHA,
        contracts.SUPPLEMENT: contracts.SUPPLEMENT_SHA,
        contracts.EARLY: contracts.EARLY_SHA,
    }
    code = {
        **parent["code_sha256"],
        "scripts/analysis/run_city_contract_transfer.py": TRANSFER_SHA,
        "scripts/analysis/run_city_contract_check.py": contracts.SOURCE_SHA,
    }
    for path, digest in code.items():
        _verified(ROOT / path, digest)
    for path, digest in parent["inputs"].items():
        _verified(OUTPUT_ROOT / path, digest)
    volumes = contracts.observations()
    loans = {}
    for k, path in zip(contracts.CITIES, (SOURCE, SZ), strict=True):
        doc = json.loads(_verified(path, parent["inputs"][path.name]))
        rows = doc["sources"][k] if k == "北京" else doc["sources"]
        loans[k] = {r["observation_month"]: r for r in rows}
        if len(loans[k]) != len(rows):
            raise ValueError("duplicate monthly account")
    old = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c
        for panel in parent["publication_proxy"].values()
        for group in panel.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, at, m = w["origin"], w["issued_on"], w["reference_month"]
        if (
            at
            >= min(parent["deposit_available_at"], parent["shenzhen_available_at"])[:10]
        ):
            raise ValueError("review acquisition day")
        return {
            k: decide(
                c["forecast_pct"],
                old.pop((t, at, m, k)),
                evidence(k, t, at, volumes[k], loans[k])
                if k in loans and t >= START
                else None,
            )
            for k, c in w["cities"].items()
        }

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_contract_finance", rule, focus)
    if old:
        raise ValueError("unused histories")
    events(result)
    result["code_sha256"].update(code)
    helper = "scripts/analysis/city_contract_finance.py"
    result["code_sha256"][helper] = sha256((ROOT / helper).read_bytes()).hexdigest()
    result["inputs"].update(parent["inputs"])
    result["inputs"][PARENT.name] = PARENT_SHA
    result["sources"] = {p.relative_to(ROOT).as_posix(): h for p, h in sources.items()}
    result["contracts_checked_on"] = "2026-12-13"
    for key in parent:
        if "available" in key:
            result[key] = parent[key]
    for stage, group in result["joint"].items():
        for city, local in group["focus"]["local"].items():
            net = local["all"]["net"]
            result["checks"][f"{stage}_{city}"] = (
                net["B"] > max(0, net["M"])
                and local["all"]["drop_best"] > 0
                and local["earlier"]["net"]["B"] > 0
            )
        for key in ("primary", "external", "joint"):
            p = group if key == "joint" else result["publication_proxy"][key][stage]
            for period in ("all", "recent"):
                result["checks"][f"{key}_{stage}_{period}_gain"] = advance_gate(
                    p[period], "initial"
                )
    return gates(result)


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
