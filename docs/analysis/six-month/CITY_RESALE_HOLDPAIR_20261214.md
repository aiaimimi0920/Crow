# 同一张表的纠错只算一次：历史改善仍在，但最后 32 个月没有触发

2026-12-14 · [回放约定](CITY_RESALE_HOLDPAIR_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_holdpair.py) · [入口](../../../scripts/analysis/run_city_resale_holdpair.py)

上月首次更新 E 因新房换月等条件暂缓了 N 的翻向，下月初判 L 用的是同一张价格表。若 L 又与 E 的暂缓方向冲突，B 只延续该方向一次，幅度取新旧较小。不要求更早三次判断的进度门槛，不用 E 的结果；E 的结果只在事后交叉评分。

|初判|N → B|救 / 误|近期 70 月净增|MAE 差（百分点）|去最好两年|
|---|---:|---:|---:|---:|---:|
|四城 / 700|557 → 561|5 / 1|0|+0.00139|+1|
|外十二 / 1872|1459 → 1476|19 / 2|+7|−0.01216|+5|
|52 城 / 8112|6593 → 6641|60 / 12|+13|−0.00569|+14|
|简化同城|6117 → 6110|25 / 32|−3|+0.00031|−18|
|另 16 城|1990 → 1990|6 / 6|0|+0.00002|−2|

**同为净 +48，并非同一批纠正。** 相比[刚转向](CITY_RESALE_NEWTURN_20261214.md)，共同 50 项净 +38，放弃的 42 项净 +10，新增的 22 项也净 +10；动作从 92 减到 72，近期净增从 +4 提到 +13。六相位 +11、+5、+7、+13、+4、+8，覆盖不变。12 / 24 月整月区块命中差区间 [+0.173,+1.146] / [+0.185,+1.085] 个百分点，MAE 差区间均低于零；探索后的区间不代表独立验证。

**两窗不能相加。** 72 次中，两窗都纠正 58、都误改 11、仅早窗纠正 1、仅晚窗纠正 2。按同城同表早晚窗各半，净 +47；同城隔七月取一次保留 70 次净 +45。按晚窗起点，31 个动作月合并为 5 段，分别为 2014-02…08、2015-03…2017-03、2019-04…2020-04、2020-11…2022-06、2023-03…08，净 +21、+6、+7、+12、+1。按月 / 段等权每次平均净 +0.646 / +0.639，删最佳段净 +26。简化同城两窗均误改 30 次，隔七月仍净 −6。四城近期只在 2021-10 同时改动北京和温州，一误一救，MAE 增加 0.00777。保留修订 N。

## 为什么最近的漏涨完全没有改善

事后按最后动作月切开，**2023-09 至 2026-04 共 32 个初判月**，上月初判到更新 N 严格翻向仅 6 次，换月暂缓一次都没触发。52 城 1,664 次中，实涨 39，报涨 5 且全对（北京 2024-07…09、成都 2024-08…09）；其余 34 次漏涨，18 次实际涨幅至少 1%。总体 1,630 次命中，看似很高，但全部判跌也能对 1,625 次，**上涨召回仅 5/39**。

- 34 次分布：深圳 9、北京 7、沈阳 5、广州和徐州各 4、成都 3、厦门和无锡各 1。四城报中 3/10，外十二报中 2/24。上月及当月的初判、更新 N 四次全判跌的有 32/34。等当次更新没有救回其中任何一行。
- 更正面板原有七版初判中，只有 U 在漏涨里报涨一次（北京 2026-04，实际约 +0.20%），全段 U 报涨 60 次却误报 58 次。**限制在这些版本中选方向，最多只能再找回一次。** 面板旧列 D 不是本文换月 D。上限不涉及其他信号，不是事前可知的择优成绩。
- 此段是事后诊断，不是新留出。下轮需要在各版一致看跌时提供独立的本地信息，而不是只裁决现有版本冲突。

以下可用更正回执独立复核上述旧版本上限（逐行读 N，无需模型模块）：

```python
import json
from pathlib import Path
from collections import Counter

panels = json.loads(Path("artifacts/analysis/city-resale-rebase-20261214-v1.json").read_bytes())["publication_proxy"]
rows = []
for panel in panels.values():
    a, b = [panel[s]["windows"][-33:] for s in ("initial", "revision")]
    assert a[1]["origin"] == "2023-09-12" and a[-1]["origin"] == "2026-04-12"
    for j in range(1, 33):
        for k, c in a[j]["cities"].items():
            seq = [w["cities"][k]["forecast_sign"]["N"] for w in (a[j-1], b[j-1], a[j], b[j])]
            rows.append((a[j]["origin"], k, c, seq))

misses = [(t,k,c,s) for t,k,c,s in rows if c["observed_sign"] != s[2]]
print(len(rows), len(misses), sum(c["observed_sign"]>0 for _,_,c,_ in rows))
print(Counter(tuple(s) for _,_,_,s in misses), Counter(k for _,k,_,_ in misses))
for arm in rows[0][2]["forecast_sign"]:
    up = [c["observed_sign"] for _,_,c,_ in rows if c["forecast_sign"][arm]>0]
    print(arm, up.count(1), up.count(-1), sum(c["forecast_sign"][arm]>0 for _,_,c,_ in misses))
```

独立按整数价链、对数速度核验三面板的双方时钟、覆盖、幅度、交叉表、七月间隔、重叠段、相位及区块；236 份输入和 486 份代码哈希一致。

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_holdpair --output artifacts/analysis/city-resale-holdpair-20261214-repeat.json
```

回执 city-resale-holdpair-20261214-v1.json SHA-256：`f0571f948427b73b2bbaebf3e6dde2db6f8e3d86dc8132062927eb252c6bb166`。
