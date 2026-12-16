# 用年累计面积差重建四周成交：新增量字段，没有新增稳定收益

2026-12-14 · [回放约定](CITY_RESALE_TURNSPAN_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_turnspan.py) · [入口](../../../scripts/analysis/run_city_resale_turnspan.py)

**量在回升不等于模型漏判了回升。** 按 2022–2025 同月同城对照，初判把 2022-08 扬州、12 月青岛误改为上涨，更新误改 2022-10 厦门、12 月青岛。四城未触发。旧研究找回的北京 2024-07、08、09，修订 N 初判已经全部报涨。

## 先核口径

[提取脚本](../../../scripts/analysis/run_city_resale_turnspan_source.py)对照[逐周目录](CITY_VOLUME_CHAIN_SOURCES_20261213.csv)和[锚月目录](CITY_WEEKLY_TURNOVER_SOURCES_20261213.csv)，从 150 份已核 SHA 的国金证券房地产周报重取 **1,284 行**。用 PyMuPDF 1.28.6 读取，另用 pypdf 7.3.1 逐行核对周面积、周同比、年累计面积、年同比四个字段。原六城之外新增杭州 144、南京 91、南宁 145、韶关 29 行，无锡零完整行，均保留原分母。全国目录行业 451、机构 10000082 在 2026 年 1 月至 4 月 11 日本次查询没有返回记录，不能推断没有发布。

- [原表例](https://pdf.dfcfw.com/pdf/H3_AP202407081637663533_1.pdf)。仅用七列完整的二手房备案面积，不当作纯住宅成交价。2023-02 锚表月同比列缺失，整表无合格行。锚日之前必须公开，附件链接和文件日也计入。两次年累计差近似四周面积，上年同期由各自年同比反推，按舍入区间同一个量只取一次，不将周增速均值当成交增幅。
- 11 城 × 48 月 = 528 行，77 行无锚、100 行无当周完整城市值、220 行无可用的四周前同年同商周表、12 行缺对应城市、4 行逐周加总冲突。余 115 行中 53 行能核齐四周，62 行只核两端；24 行同比方向无法排除舍入翻转。冲突为 2022-05 厦门、2024-04 深圳和杭州、2024-08 杭州，不用它们改判。
- 以新空路径运行 `venv/Scripts/python -B -m scripts.analysis.run_city_resale_turnspan_source --cache <已核原件目录> --output artifacts/analysis/city-resale-turnspan-source-repeat.json`。正式取数回执 `city-resale-turnspan-source-20261214-v1.json` SHA-256 `2b5a08aded6e0512be08c28bdfa6ee0a010e871afb018671102e80fb3f3d9b43`。提取时钟为 2026-12-14，重取时间会变化。

## 对换月 D 的净命中

|组别|初判|首次更新|
|---|---:|---:|
|四城|0|0|
|外十二|−1|−2|
|52 城|−2|−2|
|简化同城|0|−1|
|另十六|−1|−1|

52 城净损失全部来自原六城，幅度 MAE 多 0.00030 / 0.00028 个百分点。只看逐周可核者净 −1 / 0；只看锚周不看四周差净 −6 / −3。新增量城市中，主面板韶关、无锡未触发；另十六里南宁在 2022-10 两时点均误改，杭州和南京未触发。不能把不同模型组相加。保持 N。

独立枚举每对两张表的 16 种舍入端点，核验选版、缺口、年度边界、每次信号及五组全期和近期各臂、方向覆盖、幅度、分城、去 2024、相位、两种区块。核对 217 份输入和 449 份代码。

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_turnspan --output artifacts/analysis/city-resale-turnspan-20261214-repeat.json
```

回执 city-resale-turnspan-20261214-v1.json SHA-256：`ce1835760d3bcd63ccb9991944cca9926955ce3598a0df76fa67c5800e7f4273`。
