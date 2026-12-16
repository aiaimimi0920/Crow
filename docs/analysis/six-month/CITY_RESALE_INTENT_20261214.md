# 购房计划与看涨比例同时回落，不能证明反弹会失败

2026-12-14 · [回放约定](CITY_RESALE_INTENT_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_intent.py) · [入口](../../../scripts/analysis/run_city_resale_intent.py)

**对换月 D，四城初判和更新均少对 12 次。** 两者各改 22 次，纠正 5、改错 17。
这不是全国购房需求普遍无效，而是不能用一个季度的同比下降否决已开始恢复的城市。

## 新核的问卷口径

[提取器](../../../scripts/analysis/city_resale_intent_source.py)对照[原索引](CITY_EXPECTATIONS_20261213.md)核过 49 份 PDF。
12 份以准备购房为准，33 份以准备增加支出项目中选择购房为准。
[2016Q4](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/a9b1ce7ec13c4ae5a77e463906b3bdc1/index.html)
和 2017Q1 两种表述数值一致，但仍不跨断点差分。[2025 年四季度](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/2026012320103962314/index.html)
等四期只列前五项，购房没列出，不当作零。2014Q3 和 2015Q1 逐张目读第 2 页为 14.2%、13.8%，
其余两套解析器核对，含一份 MuPDF 层配置告警，未用告警推断数值。

- 两时点均有 33 份当期调查、94 个出判月可同比，52 城共 4,888 行。2021 年 7–9 月所用
  [2021Q2](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/d9cd1de5424d4f8291028ac55eb193b0/index.html)
  购房同比持平、净看涨上升 5.9 个百分点；2023 年 2–3 月所用
  [2022Q4](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/c3927bd4c05f4a1fb45bd263b31287e0/index.html)
  两项下降 1.9 和 6.1 个百分点。能区分这两份报告不代表能区分所有反弹。
- [2024Q2](https://www.pbc.gov.cn/diaochatongjisi/116219/116227/5427648/index.html)两项下降 1.6、11.6 个百分点。
  北京 2024-08 和 09 初判、08 更新都被误改为下跌；2015 年 6 月初判武汉、温州、宜昌亦然。

| 面板 | 初判 D → B | 更新 D → B | 初判 MAE（百分点） | 更新 MAE |
|---|---:|---:|---:|---:|
| 四城 / 700 | 557 → 545 | 575 → 563 | 2.67819 → 2.68868 | 2.53115 → 2.53938 |
| 外十二 / 1,872 | 1,459 → 1,439 | 1,519 → 1,493 | 2.58230 → 2.58703 | 2.45699 → 2.46340 |
| 52 城 / 8,112 | 6,593 → 6,574 | 6,749 → 6,721 | 2.10140 → 2.10253 | 2.01161 → 2.01285 |

52 城初判 183 次改判全部转跌，更新 212 次有 211 次转跌。半年实跌至少 1% 时多对 38 / 41 次，
实涨至少 1% 却少对 71 / 75 次。删任一被用到的报告后净增范围 −32 至 −5 / −43 至 +1；
近期 −7 / −2。简化 52 城反而 +50 / +91，另 16 城 −2 / +1，不能跨模型挪用。覆盖不变。
核对 189 项输入、396 项代码，另行核算可见月、所有臂成绩、删季、12 和 24 月区块。保留修订 N。

提取需要原缓存和 PyMuPDF、pypdf，入口为 `-m scripts.analysis.city_resale_intent_source --cache <缓存> --output <新路径>`。
`city-resale-intent-source-20261214-v1.json` 指纹 `8fdd67983761974dc6adca59e9628ff1a6f01aad08c869f5d0a4d398767b2747`。
原附件于 12 月 13 日取得，本次 14 日提取；重新提取须按事实行比对，提取时间不同。

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_intent --output artifacts/analysis/city-resale-intent-20261214-repeat.json
```

回执 city-resale-intent-20261214-v1.json SHA-256：`982b8d1c2f50297a8a640d9fc64d149424b84d4b950c88cd28ebe9b183c18e64`。
