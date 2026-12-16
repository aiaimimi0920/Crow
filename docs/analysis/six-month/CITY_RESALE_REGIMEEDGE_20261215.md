# 主 52 城净增 25 / 24：只有两张价格表，不能升级原判

2026-12-15 · [事后检验约定](CITY_RESALE_REGIMEEDGE_PROTOCOL_20261215.md) · [算法](../../../scripts/analysis/city_resale_regimeedge.py) · [回放](../../../scripts/analysis/run_city_resale_regimeedge.py)

**有历史增量，不能认定前瞻改善。** 已看过[抽票概率排序结果](CITY_RESALE_REGIMELEAD_20261215.md)，下面用于解释该结果。
保留目标城 J 报涨、本地涨势未受保护、慢模型涨分超过 2/3、两池各至少三名其他强涨分城市。
主 52 去掉目标后有 n 人，若 J 跌票至少 floor(n/2)，即允许比严格多数少一票，则改报 −J/2。
仍分别用 t−2 / t−1 及以前已公开的表，结算 t+1…t+6。初判与更新的各自分母不变。

|初判 / 更新|J 命中 → P 命中|J → P 的 MAE，百分点|方向覆盖数|末 70 期净增|
|---|---|---|---:|---:|
|四城 700|579 → 580；594 → 595|2.57776 → 2.57604；2.41901 → 2.41729|694 / 695|0 / 0|
|主 52 城 8112|6688 → 6713；6794 → 6818|2.03442 → 2.03035；1.92493 → 1.92125|8107 / 8107|+3 / +2|
|余 48 城 7488|6162 → 6186；6257 → 6280|1.99902 → 1.99478；1.89221 → 1.88839|7483 / 7483|+3 / +2|
|另 16 城 2496|2071 → 2082；2092 → 2098|2.08497 → 2.07737；1.97665 → 1.97285|2495 / 2495|+5 / 0|

- 改判都对，所有目标月都向上放宽半格仍然下跌。主组两版共用 23 个城和价月组合。
  2014-03 价表各 22 次与[BLOCDRIFT 的 B](CITY_RESALE_BLOCDRIFT_20261215.md)重合，
  含四城唯一的宜昌。仅 2021-09 价表给出旧 B 外的新增纠正：初判西宁、西安、长沙；更新无锡、长沙。
  原 B 另各有 2 次主组纠正不在 P 中。两者取并集主组净 +27 / +26、MAE 差 −0.00410 / −0.00371，四城仍各 +1。
- P 与并集去掉贡献最大的两年、去两个目标价月再去一城，净增最差都为零；P 的 12 和 24 月区块
  命中差 95% 区间下界在四组两版全为零。不是 49 个独立成功事件。
- 主组要求严格过半只剩 +3 / +2；比严格多数少两票与少一票结果相同。
  另 16 城少两票变成 +23 / +18，各比 P 多 12 次，全部已在旧 B 中。
  等数抽票过半概率至少 1/4，在主组等价于 P，在另 16 等价于少两票。
- 完全不检查慢模型的 D 保留本地涨势保护。四城两版各多改错 19 次，全部来自北京，
  其中 9 次在 2022 年、5 次在 2024 年。并非每座城市都会一起随全国转向。

## 哪一项过滤在起作用？（事后补查）

在 D 的动作内，分别只要求本城慢模型强涨或只要求两组各有至少三名其他强涨城。下列均为相对 J 的净多对数。

|初判 / 更新|D 不限制|仅本城强涨|仅两组人数足够|两者都要 P|
|---|---:|---:|---:|---:|
|四城|−18 / −18|+1 / −7|+1 / +1|+1 / +1|
|主 52 城|+2 / −3|+24 / +18|+26 / +26|+25 / +24|
|余 48 城|+20 / +15|+23 / +25|+25 / +25|+24 / +23|
|另 16 城|+11 / +7|+11 / +7|+11 / +6|+11 / +6|

本城强涨不是必要条件。仅看人数就能挡住北京这 19 次误改，但不能据此宣称隐藏状态比普通价格广度更好。
补查复算：令 d 为本轮、prior 为 REGIMEPAIR 的 JSON；每组输出按上表列序的（动作数，净多对）。

```python
for stage,g in d['publication_proxy'].items():
 rows=[]
 for w,u in zip(g['windows'],prior['publication_proxy'][stage]['windows'],strict=True):
  strong={k for k,c in u['cities'].items() if c['regime'] and c['regime'][0]>2/3+1e-12}
  for k,c in w['cities'].items():
   if 'D' not in c['flags']:continue
   same=k in strong
   peers=all(len((strong & set(g['groups'][pool]))-{k})>=3 for pool in ('joint','market16'))
   assert (same and peers)==('P' in c['flags'])
   rows.append((k,same,peers,-c['observed_sign']))
 for group in g['checks']:
  print(stage,group,[(len(selected),sum(selected)) for rule in range(4)
    for selected in [[v for k,a,b,v in rows if k in g['groups'][group]
      and (not rule&1 or a) and (not rule&2 or b)]]])
```

独立逐行核对年度保护、半格目标压力、四种投票边界、旧动作并集、共同期真值、全期和近期命中、覆盖、MAE。
273 项来源、530 项输入、1043 项代码摘要核对。仅历史公开日回放，实际签发、实收及冻结留出不动。
复算用新名：`venv/Scripts/python -B -m scripts.analysis.run_city_resale_regimeedge --output artifacts/analysis/city-resale-regimeedge-repeat.json`。
回执 SHA-256 `dcc8da012b5c2ee13cd306f74e87486a551520b8ec8c9e69f3c09de022a1b482`。
