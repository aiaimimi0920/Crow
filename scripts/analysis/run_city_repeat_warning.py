"""Check repeated reversal warnings only after a prior miss has matured locally."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import fsum, prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REPEAT_WARNING_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ad75ae02f6a9e41f381bd81bd667befba835c072545cce657c8c8b8aa324057b"
PARENT = OUTPUT_ROOT / "city-liquidity-winter-20261213-v1.json"
PARENT_SHA = "66eb1956d5d3b3c9d2a40bd587a1704562b6f4940f7c40a2da1cc4e9e1d1a0f4"
History = dict[date, tuple[int, date]]
MODES = ("all", "strong", "repeat", "both")


def path(cal: Calendar, k: str, m: date, at: date, n: int) -> list[int]:
    months = [add_months(m, i) for i in range(1 - n, 1)]
    if not all(j in cal and k in cal[j][1] for j in months):
        return []
    if any(cal[j][0] > at for j in months):
        raise ValueError("unpublished price")
    return [round(10 * cal[j][1][k]) for j in months]


def state(ticks: list[int]) -> int:
    if len(ticks) < 17:
        return 0
    last = ticks[-17:]
    signs = {direction(prod(last[i : i + 6]) - 1000**6) for i in range(12)}
    return signs.pop() if len(signs) == 1 else 0


def mature(
    cal: Calendar, k: str, history: History, m: date, at: date, s: int
) -> str | None:
    for gap in range(1, 13):
        finish = add_months(m, -gap)
        if finish not in history:
            continue
        then, start = history[finish]
        if then != s:
            continue
        if start >= add_months(finish, -6):
            raise ValueError("misaligned prior forecast")
        months = [add_months(finish, i) for i in range(-5, 1)]
        if any(j not in cal or cal[j][0] >= at or k not in cal[j][1] for j in months):
            continue
        distance = (m.year - start.year) * 12 + m.month - start.month
        y = path(cal, k, m, at, distance + 5)
        if y and all(s * (prod(y[i : i + 6]) - 1000**6) > 0 for i in range(distance)):
            return str(finish)[:7]
    return None


def rank(ticks: list[int], peers: list[list[int]], s: int) -> list[int]:
    if len(peers) != 16 or not all(len(p) == 6 for p in peers):
        return []
    return [
        sum(s * (prod(ticks[j : j + 3]) - prod(p[j : j + 3])) > 0 for p in peers)
        for j in (0, 3)
    ]


def select(
    cal: Calendar,
    k: str,
    history: History,
    t: date,
    m: date,
    at: date,
    peers: list[list[int]],
    n: float,
) -> dict | None:
    ticks = path(cal, k, m, at, 17)
    s = state(ticks)
    if not s or s * direction(n) >= 0:
        return None
    finish = add_months(t, 6)
    if history and max(history) >= finish:
        raise ValueError("nonchronological warnings")
    old = mature(cal, k, history, m, at, s)
    history[finish] = (s, m)
    counts = rank(ticks[-6:], peers, s)
    strong = bool(counts and min(counts) > 8)
    return {
        "side": s,
        "earlier_end": old,
        "counts": counts,
        "all": True,
        "repeat": old is not None,
        "strong": strong,
        "both": strong and old is not None,
    }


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
            x != n or flags.get("repeat", False),
            x != n,
        ),
        warning=info,
    )
    if out["forecast_pct"]["N"] != n:
        raise ValueError("changed control")
    return out


def effect(rows: list[dict], mode: str) -> dict:
    gains = []
    errors = []
    for c in rows:
        if c["warning"] and c["warning"][mode]:
            n, y = c["forecast_pct"]["N"], c["observed_pct"]
            gains.append(-direction(n) * c["observed_sign"])
            errors.append(abs(y + n / 2) - abs(y - n))
    return {
        "n": len(rows),
        "gained": gains.count(1),
        "lost": gains.count(-1),
        "net": sum(gains),
        "mae_delta_pp": fsum(errors) / len(rows),
    }


def compare(ws: list[dict]) -> dict:
    return {
        mode: effect([c for w in ws for c in w["cities"].values()], mode)
        for mode in MODES
    }


def focus(ws: list[dict]) -> dict:
    others = [c for w in ws for k, c in w["cities"].items() if k != "北京"]
    bj = [w["cities"]["北京"] for w in ws if "2020-01" <= w["origin"][:7] <= "2022-07"]
    return {
        **overview(ws),
        "warnings": compare(ws),
        "without_beijing": {mode: effect(others, mode) for mode in MODES},
        "bj_window": {mode: effect(bj, mode) for mode in MODES},
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    ref = load_inputs()[1]
    prior = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c["forecast_pct"]
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }
    histories: dict[tuple[str, bool], History] = {}

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        origin, issued, month = w["origin"], w["issued_on"], w["reference_month"]
        t = date.fromisoformat(origin).replace(day=1)
        at = date.fromisoformat(issued)
        m = date.fromisoformat(month + "-01")
        revised = origin != issued
        if add_months(t, -1 if revised else -2) != m:
            raise ValueError("wrong horizon")
        peers = [path(ref, k, m, at, 6) for k in BASKET]
        result = {}
        for k, c in w["cities"].items():
            old = prior.pop((origin, issued, month, k))
            info = None
            if old["N"] == old["X"] == old["Z"] == old["D"] and direction(old["N"]):
                info = select(
                    cal,
                    k,
                    histories.setdefault((k, revised), {}),
                    t,
                    m,
                    at,
                    peers,
                    old["N"],
                )
            result[k] = decide(c["forecast_pct"], old, info)
        return result

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_repeat_warning", rule, focus)
    if prior:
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
        result["checks"][stage + "_without_beijing"] = (
            f["without_beijing"]["both"]["net"] > 0
        )
        gains = f["warnings"]
        result["checks"][stage + "_independent"] = gains["both"]["net"] > max(
            gains[k]["net"] for k in ("repeat", "strong")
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
