# 企业存款绝对收缩未能预警湖北，主组新增只在湖南

2026-12-15 · [协议](CITY_RESALE_FIRMFLOW_PROTOCOL_20261215.md) · [逐表余额](CITY_RESALE_FIRMFLOW_SOURCES_20261215.csv) · [提取](../../../scripts/analysis/city_resale_firmflow_source.py) · [判断](../../../scripts/analysis/city_resale_firmflow.py) · [回放](../../../scripts/analysis/run_city_resale_firmflow.py)

对照 [LOADLEASE](CITY_RESALE_LOADLEASE_20261215.md)。J 涨且二手环比、同比均涨时，若省内住户近三月存款增量比上年同期高、
贷款增量低，并且非金融企业存款余额低于上年同月，转报 −J/2；父组合已改过的不再改。没有改变目标、起点和方向覆盖。

|初判 / 首次更新|原组合 → 本轮命中|本轮 MAE，百分点|本轮相对原组合去最好段净增|
|---|---|---|---|
|四城 700|590 / 603 不变|2.56941 / 2.41501|0 / 0|
|主 52 城 8112|6765 / 6869 → 6767 / 6870|2.02856 / 1.91995|0 / −1|
|余 48 城 7488|6228 / 6323 → 6230 / 6324|1.99346 / 1.88719|0 / −1|
|另 16 城 2496|2080 / 2097 不变|2.08424 / 1.97730|0 / 0|

- **为什么漏掉湖北？** [2018 年 11 月表](https://wuhan.pbc.gov.cn/wuhan/123468/3710061/2018121910240470949.xls)
  到 12 月 19 日可用。2019 年 1 月初判时企业存款 16533.01 亿元，近三月增量虽较上年同期少，余额却未同比减少。
  直到 5 月初判用到的 3 月表都是如此。1 月表从 2 月 20 日可见，住户贷款也不再少增。
  如果改用企业增量少增，四城和只看住户的动作完全相同，初判救 6 误 3，更新救 4 误 4。
  2018 年 12 月和 2019 年 1 月，两版对武汉、宜昌都能改对，但对同省襄阳均改错。
- 主检在湖南初判救 3 误 1、更新救 2 误 1。岳阳与常德共用同一省表，初判用 2019-07、更新用 06。
  另有长沙 2021-06 双版误改和 11 月初判改对。再要求企事业等贷款多增，样本内可排除长沙误改，
  但更新只剩同一张表，不算通过。去 2019 净增 0 / −1，四城和另组均无新增动作。保留 J。
- [原始链接、摘要和日期](CITY_RESALE_PROVINCEFLOW_SOURCES_20261215.csv)与[住户表](CITY_RESALE_PROVINCESAVE_SOURCES_20261215.csv)
  按省月、摘要对齐。399 份中 308 XLS、23 XLSX、62 PDF、6 HTML。另用 xlrd（不解析无关的循环定义名称）、
  openpyxl、pypdf 及 HTML 相邻文本核对 798 格一致；浙江 2018-08 原存款矛盾仍隔离，398 份可读且无其他分项超额。
  16 月内不跨企事业贷款标签变化，贷款含机关团体，不等同房企融资。
- 按日历、CSV 和父预测独立重建可用月、增量、逐城五分支、目标连乘、全期和近期命中、覆盖及 MAE。
  锁定 331 项来源、597 项输入、1157 项代码。本次提取在所有历史签发之后，真实前瞻准确率为空，留出与实发不动。

原件复核：`python -m scripts.analysis.city_resale_firmflow_source --copies <原件目录>`，需 python_calamine、PyMuPDF。
离线复跑用新名：`python -m scripts.analysis.run_city_resale_firmflow --output artifacts/analysis/city-resale-firmflow-repeat.json`。
初回执 `3dd671fa4d2d5100cd50d0370b109fa4dd7e4416615e5d0f5e62f9339e959ea6`。补齐类型标注后结果全等，当前 v2 SHA-256 `c9c009261e9a8ff69f8f1d7a35b1c7d2eb185f1fa383ea0410b9da389a74bd2b`。
