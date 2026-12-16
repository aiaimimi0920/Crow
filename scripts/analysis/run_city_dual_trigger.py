"""Join two pinned forecast streams, then score coincident and separated reversals."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_path_match import checks
from .run_city_pulse import OMIT
from .run_city_range import diagnostics
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DUAL_TRIGGER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "49769d7060f4760cea35db7e1571f329c42457d9a13653154b06526c3986a768"
LEDGERS = {
    "city-market-force-20261213-v1.json": "29fb063207e13da44775a335592f173b793139f9e313233cbb22b8e0ef1dd543",
    "city-range-equity-20261213-v1.json": "fcbc0523556619f60e702f0dd9ba239deb361bfadf42800fb03939415186106a",
}


def combine(a: dict, b: dict) -> dict:
    pct = {k: a[k] for k in "UFAQ"}
    if any(v != b[k] for k, v in pct.items()):
        raise ValueError("unmatched reference calls")
    q = pct["Q"]
    alt = -q / 2
    t, s = a["M"], b["B"]
    if any(v not in (q, alt) for v in (t, s)):
        raise ValueError("unexpected amendment")
    active = "".join(k for k, v in (("T", t), ("S", s)) if v != q)
    pct.update(
        B=alt if active else q,
        T=t,
        S=s,
        M=alt if len(active) == 2 else q,
        N=alt if len(active) == 1 else q,
    )
    return {
        "active": active,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(a: dict, b: dict) -> dict:
    if a["cities"].keys() != b["cities"].keys() or any(a[k] != b[k] for k in DATES):
        raise ValueError("misaligned forecast streams")
    return {
        **{k: a[k] for k in DATES},
        "cities": {
            k: combine(v["forecast_pct"], b["cities"][k]["forecast_pct"])
            for k, v in a["cities"].items()
        },
    }


def separate(rows: list[dict]) -> dict:
    phases: list[list] = [[] for _ in range(6)]
    episodes: list[list[str]] = []
    affected: list[list] = []
    source: dict[str, list] = {k: [] for k in ("T", "S", "TS")}
    for w in rows:
        day = date.fromisoformat(w["origin"])
        cells = list(w["cities"].values())
        phases[(day.month - 1) % 6].extend(cells)
        changed = [c for c in cells if c["active"]]
        for c in changed:
            source[c["active"]].append(c)
        if not changed:
            continue
        if not episodes or day >= add_months(date.fromisoformat(episodes[-1][-1]), 6):
            episodes.append([])
            affected.append([])
        episodes[-1].append(str(day))
        affected[-1].extend(changed)
    groups = [paired(cs, "B", "Q") for cs in affected]
    net = sum(v["net"] for v in groups)
    return {
        "source": {k: paired(cs, "B", "Q") for k, cs in source.items()},
        "phases": [paired(cs, "B", "Q") for cs in phases],
        "episodes": [
            {**g, "origins": days, "omit_net": net - g["net"]}
            for g, days in zip(groups, episodes, strict=True)
        ],
    }


def audit(rows: list[dict]) -> dict:
    diag = diagnostics(rows)
    diag["only_equity"] = diag.pop("protected")
    outside = [
        c for w in rows if w["origin"][:4] not in OMIT for c in w["cities"].values()
    ]
    other = [c for w in rows for k, c in w["cities"].items() if k != "北京"]
    return {
        **diag,
        "outside_three": paired(outside, "B", "Q"),
        "without_beijing": paired(other, "B", "Q"),
    }


def evaluate(cal: Calendar, a: dict, b: dict) -> dict:
    xs, ys = a["windows"], b["windows"]
    calls = [project(x, y) for x, y in zip(xs, ys, strict=True)]
    rows = [score(cal, c, x) for c, x in zip(calls, xs, strict=True)]
    out: dict = {"windows": rows, "diagnostics": audit(rows)}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in a:
            continue
        stats = summarize(group, PAIRS)
        scores = stats["scores"]
        if (
            any(scores[k] != a[key]["scores"][k] for k in "UFAQ")
            or scores["T"] != a[key]["scores"]["M"]
            or scores["S"] != b[key]["scores"]["B"]
        ):
            raise ValueError("changed reference scores")
        out[key] = {**stats, **separate(group)}
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    a, b = [json.loads(_verified(OUTPUT_ROOT / k, v)) for k, v in LEDGERS.items()]
    meta, _, prices, _, _ = load_inputs()
    for field, root in (("code_sha256", ROOT), ("inputs", OUTPUT_ROOT)):
        for path, h in b[field].items():
            if path in a[field] and a[field][path] != h:
                raise ValueError("inconsistent fingerprints")
        for path, h in {**a[field], **b[field]}.items():
            _verified(root / path, h)
    for k in ("retrieval", "first_retrieval", "basket", "seed", "draws"):
        if a[k] != b[k] or a[k] != (list(meta[k]) if k == "basket" else meta[k]):
            raise ValueError("different source clocks or panel settings")
    code = {**a["code_sha256"], **b["code_sha256"]}
    code["scripts/analysis/run_city_dual_trigger.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    proxy = {}
    gates = {}
    for name, stages in a["publication_proxy"].items():
        panel = {
            s: evaluate(prices[name], p, b["publication_proxy"][name][s])
            for s, p in stages.items()
        }
        d = panel["initial"]["diagnostics"]
        g = panel["initial"]["all"]
        gates[name] = {
            **checks(panel),
            **{
                k: d[k]["net"] > 0
                for k in ("outside_years", "outside_three", "without_beijing")
            },
            "turns": d["turn_up"]["net"] + d["turn_down"]["net"] > 0,
            "up_2014": d["up_2014"]["net"] >= 0,
            "phases": all(p["net"] >= 0 for p in g["phases"]),
            "omit_episode": bool(g["episodes"])
            and all(p["omit_net"] > 0 for p in g["episodes"]),
        }
        proxy[name] = panel
    return {
        **a,
        "kind": "resale_dual_trigger_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "inputs": {**a["inputs"], **b["inputs"], **LEDGERS},
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in PRIMARY),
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
