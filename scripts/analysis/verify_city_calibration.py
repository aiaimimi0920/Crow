"""Read-only, independent audit of v1. No predictor, solver or metric imports."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from math import exp, prod
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2] / "artifacts/analysis"
DIGEST = "d2210af4a9f85a891b7147d35216a432abff21dde1b245ec80d85fcd2763ccda"
CITIES = ("北京", "武汉", "温州", "宜昌")


def load(name: str, digest: str) -> dict:
    raw = (ROOT / name).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"unverified receipt {name}")
    return json.loads(raw)


def month(s: str) -> int:
    return int(s[:4]) * 12 + int(s[5:7])


def public(s: dict) -> str:
    if "public_by_day" in s:
        return s["public_by_day"]
    stamp = datetime.fromisoformat(s["published_at"])
    return str(stamp.astimezone(timezone(timedelta(hours=8))).date())


def refit(rows: list[tuple], model: dict) -> np.ndarray | None:
    stamps = sorted({r[0] for r in rows})
    assert len(stamps) == model["months"] and len(rows) == model["rows"]
    assert (stamps[-1] if stamps else None) == model["last_origin"]
    assert max((r[1] for r in rows), default=None) == model["ready_through"]
    if len(stamps) < 36:
        assert model["coefficients"] is model["constant"] is None
        return None
    x = np.asarray([r[3] for r in rows])
    y = np.asarray([r[4] for r in rows], dtype=float)
    assert model["constant"] == (sum(y) + 1) / (len(rows) + 2)
    # Majorize the curvature globally using p(1-p) <= 1/4. The intercept
    # pseudo-pair contributes tanh(intercept/2) to the gradient, at most 1/2 curvature.
    bound = x.T @ x / 4 + np.diag([0.5] + [6] * 8)
    b = np.zeros(9)
    for _ in range(500):
        g = x.T @ (1 / (1 + np.exp(-x @ b)) - y)
        g[0] += np.tanh(b[0] / 2)
        g[1:] += 6 * b[1:]
        if np.linalg.norm(g) < 1e-9:
            break
        b -= np.linalg.solve(bound, g)
    else:
        raise ArithmeticError("independent fit failed")
    np.testing.assert_allclose(b, model["coefficients"], rtol=0, atol=1e-8)
    return b


def audit(
    g: dict, money: dict, review: dict, prices: dict, dates: dict, stage: str
) -> int:
    history: list[tuple] = []
    count = 0
    score_rows = []
    for w, m, f in zip(g["windows"], money["windows"], review["windows"], strict=True):
        at = w["issued_on"]
        assert w["origin"] == m["origin"] == f["origin"]
        assert at == (f["origin"] if stage == "initial" else f["issued_on"])
        t = month(at)
        end = max(i for i, d in dates.items() if d <= at)
        assert end == month(w["last_observation"])
        assert all(dates[i] <= at for i in range(end - 5, end + 1))
        ready = max(dates[i] for i in range(t + 1, t + 7))
        assert ready == w["label_ready"] and t + 6 == month(w["target_month"])
        available = [r for r in history if r[1] <= at]
        main = refit(available, w["model"])
        count += int(main is not None)

        def move(city: str, start: int, n: int) -> float:
            factor = prod(
                Decimal(str(prices[i][city])) / 100 for i in range(start, start + n)
            )
            return float((factor - 1) * 100)

        def sign(a: float) -> int:
            return (a > 1e-10) - (a < -1e-10)

        a = {k: move(k, end - 2, 3) for k in CITIES}
        for k in CITIES:
            other = refit([r for r in available if r[2] != k], w["other_models"][k])
            count += int(other is not None)
            c = w["cities"][k]
            flags = f["cities"][k][
                "day_signals" if stage == "initial" else "updated_signals"
            ]
            s, prev, target = sign(a[k]), move(k, end - 5, 3), move(k, t + 1, 6)
            assert abs(target - c["observed_pct"]) < 1e-10
            assert abs(a[k] - c["forecast_pct"]["initial"]) < 1e-10
            won = s == sign(target)
            x = [
                1,
                sign(prices[end][k] - 100) * s,
                sign(prev) * s,
                int(sign(prev) == s and abs(prev) > abs(a[k]) + 1e-10),
                int(bool(flags["warning"])),
                int(flags["season_conflict"]),
                s * m["money"]["sign"],
                s * sum(sign(a[j]) for j in CITIES if j != k) / 3,
                1 - 1 / (1 + abs(a[k])),
            ]
            if s:
                np.testing.assert_allclose(x[1:], c["features"], rtol=0, atol=1e-10)
                history.append((at[:7], ready, k, x, won))
            else:
                assert c["features"] is None
            assert c["constant"] == (w["model"]["constant"] if s else None)
            assert c["other_constant"] == (
                w["other_models"][k]["constant"] if s else None
            )
            for coef, key, policy in (
                (main, "p", "candidate"),
                (other, "other_p", "transfer"),
            ):
                value = a[k]
                if coef is None or not s:
                    assert c[key] is None
                else:
                    p = 1 / (1 + exp(-sum(x * coef)))
                    assert abs(p - c[key]) < 1e-8
                    if p < 0.5:
                        value *= -0.5
                assert abs(value - c["forecast_pct"][policy]) < 1e-10
                assert sign(value) == c["forecast_sign"][policy]
            score_rows.append((at, c, won, sign(target), main is not None))
    for key in ("all", "recent", "fitted"):
        rows = [
            r
            for r in score_rows
            if key == "all" or (r[0] >= "2020-07" if key == "recent" else r[4])
        ]
        o = g[key]["overall"]
        assert o["n"] == len(rows)
        for pol in ("candidate", "initial"):
            assert (
                sum(c["forecast_sign"][pol] == y for _, c, _, y, _ in rows)
                == o[pol]["hits"]
            )
            mae = np.mean(
                [
                    abs(c["forecast_pct"][pol] - c["observed_pct"])
                    for _, c, _, _, _ in rows
                ]
            )
            assert abs(mae - o[pol]["mae_pp"]) < 1e-10
        for pre in ("", "other_"):
            risk = g[key][pre + "risk"]
            for field, metric in (("p", "brier"), ("constant", "constant_brier")):
                loss = [
                    (c[pre + field] - y) ** 2
                    for _, c, y, _, _ in rows
                    if c[pre + "p"] is not None
                ]
                assert (
                    len(loss) == risk["n"] and abs(np.mean(loss) - risk[metric]) < 1e-10
                )
    return count


def main() -> None:
    if not __debug__:
        raise RuntimeError("run audit without -O")
    v = load("city-calibration-20261212-v1.json", DIGEST)
    source = {name: load(name, sha) for name, sha in v["inputs"].items()}
    all_rows = source["city-direction-20261212-v1.json"]["sources"]
    sizes = [
        s
        for name, g in source.items()
        if name.startswith("nbs-size")
        for s in g["sources"]
    ]
    fitted = total = 0
    for band in [None, *sizes[0]["bands"]]:
        data = sizes if band else all_rows
        prices = {
            month(s["observation_month"]): s["bands"][band]
            if band
            else s["city_indices"]
            for s in data
        }
        dates = {month(s["observation_month"]): public(s) for s in data}

        def group(
            receipt: dict, clock: str = "publication_proxy", selected: str | None = band
        ) -> dict:
            return (
                receipt[clock]["sizes"][selected]
                if selected
                else receipt[clock]["aggregate"]
            )

        for stage in ("initial", "revision"):
            assert not group(v, "retrieval")[stage]["windows"]
            g = group(v)[stage]
            fitted += audit(
                g,
                group(source["city-liquidity-20261212-v1.json"])[stage],
                group(source["city-review-20261212-v1.json"]),
                prices,
                dates,
                stage,
            )
            total += len(g["windows"]) * 4
    assert total == 4592 and not v["forward"]["model"]["months"]
    assert all(c["p"] is None for c in v["forward"]["cities"].values())
    print("verified city rows:", total, "independent model fits:", fitted)


if __name__ == "__main__":
    main()
