"""Paired initial and updated forecasts using only local activity visible on each day."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_registered_volume import CITIES, FILES, History, snapshot, sources
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_regime import _verified
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable, report, summarize

PARENT = OUTPUT_ROOT / "city-down-partial-20261213-v1.json"
PARENT_SHA = "a28a0a82565126ebb3c99308559ce839f532810d32cfac22c5e5b03310e516f3"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REGISTERED_GZ_PROTOCOL_20261213.md"
PROTOCOL_SHA = "f554c77f78f2c5844d05676eeb84ca2d0a3edb2299da72abd8f8d37d9c444c57"
PRICE = "city-revision-transfer-20261213-v1.json"
START = "2021-07-12"
MODES = ("B", "M", "A", "W", "H", "robust", "fresh", "up", "down", "repeat", "indexed")


def predict(n: float, local: float, info: dict, extended: dict, prior: int) -> dict:
    sign = direction(n)
    agreed = bool(sign and sign == direction(local))

    def against(q: dict, key: str) -> bool:
        return agreed and q.get(key) == -sign

    candidate = against(info, "steady")
    districts = info.get("districts", [])
    signals = {
        "B": candidate,
        "M": against(info, "net"),
        "A": against(info, "last"),
        "W": candidate and (not districts or districts.count(-sign) >= 6),
        "robust": against(info, "robust"),
        "fresh": candidate and info["lag"] == 1,
        "up": candidate and sign < 0,
        "down": candidate and sign > 0,
        "repeat": candidate and prior == -sign,
        "indexed": against(extended, "steady"),
    }
    pct = {k: -n / 2 if v else n for k, v in signals.items()}
    pct.update(N=n, I=local, H=n / 2 if candidate else n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "agreed": agreed,
        "volume": info,
        "flip": candidate,
        "roll": signals["M"],
    }


def replay(
    windows: list[dict], other: list[dict], volumes: dict[str, History], stage: str
) -> list[dict]:
    ws = []
    previous: dict[str, int] = {}
    for w, l in zip(windows, other, strict=True):
        t = w["origin"]
        if (
            any(w[k] != l[k] for k in ("origin", "issued_on", "label_ready"))
            or w["cities"].keys() != l["cities"].keys()
        ):
            raise ValueError("unpaired forecasts")
        at = date.fromisoformat(t if stage == "I" else w["issued_on"])
        cells = {}
        for k, c in w["cities"].items():
            active = k in volumes and t >= START
            info = snapshot(volumes[k], at) if active else {"status": "outside"}
            extended = (
                snapshot(volumes[k], at, True) if active and k == "深圳" else info
            )
            a = c["forecast_pct"][stage]
            b = l["cities"][k]["forecast_pct"][stage]
            call = predict(a, b, info, extended, previous.get(k, 0))
            previous[k] = call["forecast_sign"]["B"] if call["flip"] else 0
            cells[k] = {
                **call,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        ws.append(
            {
                "origin": t,
                "issued_on": str(at),
                "label_ready": w["label_ready"],
                "cities": cells,
            }
        )
    return ws


def summary(ws: list[dict]) -> dict:
    result = report(ws)
    result["press"] = summarize([w for w in ws if "2018-03" <= w["origin"] < "2021-10"])
    result["census"] = summarize([w for w in ws if "2021-10" <= w["origin"]])
    return result


def detail(cs: list[dict]) -> dict:
    valid = [c for c in cs if c["volume"]["status"] == "ok"]
    same = [c for c in valid if c["agreed"]]
    return {
        "status": dict(Counter(c["volume"]["status"] for c in cs)),
        "lags": dict(Counter(c["volume"]["lag"] for c in valid)),
        "valid": len(valid),
        "agreed": len(same),
        "missed": {
            str(v): sum(
                c["forecast_sign"]["N"] == -v and c["observed_sign"] == v for c in same
            )
            for v in (-1, 1)
        },
        "pairs": {k: paired(cs, k, "N") for k in MODES},
    }


def study(price: dict, data: dict[str, History], groups: dict, stage: str) -> dict:
    ws = {
        name: replay(
            p["windows"],
            (
                price["transfer"]["extra"]
                if name == "extra"
                else price["transfer"]["publication_proxy"][name]
            )["windows"],
            data,
            stage,
        )
        for name, p in {**price["publication_proxy"], "extra": price["extra"]}.items()
    }
    extra = ws.pop("extra")
    early: dict = {
        "main": summarize(extra[:9]),
        "bridge": summarize(extra[9:]),
        "full": summarize(extra),
    }
    common = joint(ws, groups)
    reports = {name: summary(panel) for name, panel in {**ws, "joint": common}.items()}
    # The shared revision summary calls the second trigger an exit.
    for parts in (*reports.values(), early):
        for metrics in parts.values():
            metrics["aggregate_trigger_count"] = metrics.pop("exit_count")
    checks = {
        k + "_" + s: acceptable(reports[k][s], s in ("all", "census"))
        for k in ("primary", "external", "joint")
        for s in ("all", "press", "census", "recent", "weak_years")
    }
    for s, g in early.items():
        checks[s] = acceptable(g, False)
    stable = {k: stability(common, k) for k in "BMAW"}
    checks["events"] = (
        min(
            stable["B"]["first"]["net"],
            stable["B"]["drop_two"],
            stable["B"]["drop_year_window"],
        )
        > 0
    )
    full = reports["joint"]["all"]
    checks["blocks"] = all(
        v["B"]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    sc = full["scores"]
    checks["control"] = (
        sc["B"]["hits"] > sc["M"]["hits"] and sc["B"]["mae_pp"] <= sc["M"]["mae_pp"]
    )
    windows = [
        {**w, "cities": {k: w["cities"][k] for k in CITIES}}
        for w in common
        if w["origin"] >= START
    ]
    local = {}
    for k in CITIES:
        cells = [w["cities"][k] for w in windows]
        local[k] = {
            "all": detail(cells),
            "matched": detail(cells[-34:]),
            "before_last_five": detail(cells[:-5]),
        }
        checks[k] = all(
            local[k][part]["pairs"]["B"]["net"] > 0
            for part in ("all", "before_last_five")
        )
    return {
        "reports": reports,
        "windows": windows,
        "local": local,
        "extra": early,
        "stability": stable,
        "checks": checks,
        "passed": all(checks.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    price = json.loads(_verified(OUTPUT_ROOT / PRICE, parent["inputs"][PRICE]))
    groups = parent["groups"]
    data = sources()
    result = {
        label: study(price, data, groups, stage)
        for label, stage in (("initial", "I"), ("revision", "N"))
    }
    files = [
        "scripts/analysis/run_city_registered_gz.py",
        "scripts/analysis/city_registered_volume.py",
        "scripts/analysis/run_city_contract_transfer.py",
        "scripts/analysis/run_city_contract_check.py",
    ]
    return {
        **{
            k: parent[k]
            for k in (
                "verified_forecast_accuracy",
                "historical_vintage_verified",
                "groups",
                "draws",
                "seed",
                "early_csv_sha256",
                "sensitivity_only",
            )
        },
        "kind": "city_registered_gz_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "sources": {f.relative_to(ROOT).as_posix(): h for f, h in FILES.items()},
        "code_sha256": {
            **parent["code_sha256"],
            **{file: sha256((ROOT / file).read_bytes()).hexdigest() for file in files},
        },
        **result,
        "passed": all(r["passed"] for r in result.values()),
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
