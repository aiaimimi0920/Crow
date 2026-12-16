"""Out-of-panel support for the locked, unmodified reversal warnings."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified
from .run_city_repeat_warning import effect

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_WARNING_ECHO_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ab854e8971aea88cd3a8065af0080a47e531d235d54cbb4e9086746fd08a2590"
PARENT = OUTPUT_ROOT / "city-repeat-warning-20261213-v1.json"
PARENT_SHA = "4c0cbc4d0504dc0db8d817d182d8502e082d0867852eb228d6d589a29079519d"
MODES = ("all", "isolated", "minority", "both")
Key = tuple[str, str, str]


def clock(w: dict) -> Key:
    return w["origin"], w["issued_on"], w["reference_month"]


def support(groups: list[dict], side: int) -> dict:
    if len(groups) != 4 or not all(groups) or side not in (-1, 1):
        raise ValueError("invalid reference panel")
    echoes = majorities = 0
    for g in groups:
        echoes += any(c["warning"] and c["warning"]["side"] == side for c in g.values())
        majorities += 2 * sum(
            c["forecast_sign"]["N"] == -side for c in g.values()
        ) > len(g)
    return {
        "side": side,
        "echoes": echoes,
        "majorities": majorities,
        "all": True,
        "isolated": echoes < 2,
        "minority": majorities < 2,
        "both": echoes < 2 and majorities < 2,
    }


def index(proxy: dict) -> dict[Key, dict]:
    out: dict[Key, dict] = {}
    for name, p in proxy.items():
        for stage in p.values():
            for w in stage["windows"]:
                panels = out.setdefault(clock(w), {})
                if name in panels or any(
                    set(g) & set(w["cities"]) for g in panels.values()
                ):
                    raise ValueError("duplicate panel or city")
                panels[name] = w["cities"]
    if any(
        set(g) != set(proxy) and (set(g) != {"primary"} or t[:7] >= "2013-05")
        for (t, _, _), g in out.items()
    ):
        raise ValueError("mismatched panel clock")
    return out


def decide(f: dict, prior: dict, info: dict | None) -> dict:
    x, n = f["B"], prior["N"]
    if prior["X"] != x or any(prior[k] != f[k] for k in "UQTDZ"):
        raise ValueError("changed base")
    if info and n != x:
        raise ValueError("changed prior decision")
    flags = info or {}
    out = forecast(
        f,
        (
            x != n or flags.get("both", False),
            x != n or flags.get("isolated", False),
            x != n,
        ),
        warning=info,
    )
    if out["forecast_pct"]["N"] != n:
        raise ValueError("changed control")
    return out


def compare(ws: list[dict]) -> dict:
    return {
        mode: effect([c for w in ws for c in w["cities"].values()], mode)
        for mode in MODES
    }


def focus(ws: list[dict]) -> dict:
    rows = [c for w in ws for c in w["cities"].values()]
    return {
        **overview(ws),
        "warnings": compare(ws),
        "weak_years": compare([w for w in ws if "2022" <= w["origin"][:4] <= "2025"]),
        "by_side": {
            str(s): {
                m: effect([c for c in rows if c["observed_sign"] == s], m)
                for m in MODES
            }
            for s in (-1, 1)
        },
        "response": {
            str(i): effect(
                [c for c in rows if c["warning"] and c["warning"]["echoes"] == i], "all"
            )
            if any(c["warning"] and c["warning"]["echoes"] == i for c in rows)
            else None
            for i in range(5)
        },
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    prior = index(parent["publication_proxy"])
    consumed: set[tuple[Key, str]] = set()

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        key = clock(w)
        groups = prior[key]
        (name,) = [k for k, g in groups.items() if g.keys() == w["cities"].keys()]
        if (key, name) in consumed:
            raise ValueError("duplicate replay")
        consumed.add((key, name))
        others = [g for k, g in groups.items() if k != name]
        result = {}
        for k, c in w["cities"].items():
            old = groups[name][k]
            alert = old["warning"]
            info = support(others, alert["side"]) if others and alert else None
            result[k] = decide(c["forecast_pct"], old["forecast_pct"], info)
        return result

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_warning_echo", rule, focus)
    if len(consumed) != sum(map(len, prior.values())):
        raise ValueError("unmatched prior predictions")
    events(result)
    for field in ("inputs", "code_sha256"):
        result[field].update(parent[field])
    result["inputs"][PARENT.name] = PARENT_SHA
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    for stage, g in result["joint"].items():
        f = g["focus"]
        result["checks"][stage + "_outside_two"] = f["outside_two"]["net"] > 0
        result["checks"][stage + "_weak_years"] = f["weak_years"]["both"]["net"] >= 0
        gains = f["warnings"]
        result["checks"][stage + "_independent"] = gains["both"]["net"] > max(
            gains[k]["net"] for k in ("isolated", "minority")
        )
        for name in ("primary", "external"):
            panel = result["publication_proxy"][name][stage]
            panel["warnings"] = compare(panel["windows"])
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
