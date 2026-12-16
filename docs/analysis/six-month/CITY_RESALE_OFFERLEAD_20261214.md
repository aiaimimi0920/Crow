# 挂牌均价相对转强：五次可比初判只救回深圳一次

2026-12-14 · [回放约定](CITY_RESALE_OFFERLEAD_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_offerlead.py) · [入口](../../../scripts/analysis/run_city_resale_offerlead.py)

[十二份目录](CITY_SEARCH_PRESSURE_SOURCES_20261213.csv)重新取得的 PDF 与原摘要一致。[取数](../../../scripts/analysis/run_city_resale_offerlead_source.py)排除 2025-01 列名误标和 03 无文字表，十期 × 44 城的页码、均价、同比用 PyMuPDF 与 pypdf 独立提取一致。实际取数 2026-12-14T10:55:33.361594+08:00，不能倒推当时已经入库。

**跨版不能直接当成同口径。** 唯一可比的 2025-02 → 2026-02，按两期均价计算的同比与后表印出数有 44/44 城即使容许末位半格也不相容。印出数高 1.07 至 5.40 个百分点，中位 2.52。北京 53391 → 46515 元/㎡ 计算 −12.88%，印出 −10.39%；深圳 61713 → 55549 计算 −9.99%，印出 −8.42%。未找到解释这一差异的版本说明，不推断原因或修订原值。

|起点|实涨 / 44|名单内双领先改判：初判|首次更新|
|---|---:|---|---|
|2025-06|0|误天津、无锡|误无锡|
|2025-07|0|误成都、无锡|误成都|
|2025-11|0|无|无|
|2025-12|3|救深圳|救深圳|
|2026-03|6|误海口|误海口|

四月、九月表迟到，只在六月、十一月用作已公开的前表。五次共 220 城月，只有 9 次实涨。与[两路合并 A](CITY_RESALE_DUALORIGIN_20261214.md)同起点同覆盖，52 城初判救 1 误 5，更新救 1 误 3，8112 行 MAE 分别增加 0.000529、0.000241 个百分点。虽高于同月名单中等数盲选的净期望 −169/33、−103/33，但去京深后净 −5、−3。外十二净 −1、0，四城无触发，另 16 城没有资料。不限名单均净 −20；单用水平领先净 −10、−9，单用同比改善领先净 −11、−9。**不采用。**

原件回执 `city-resale-offerlead-source-20261214-v1.json` SHA-256：`b43829dcfdd05559801b682465c14334d1ab48dc4870fc7f74ba3fb54f927b3c`。以目录编号命名的 PDF 缓存目录为 `$cache`，安装 PyMuPDF 后可独立重取：

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_offerlead_source --cache $cache --output artifacts/analysis/city-resale-offerlead-source-20261214-repeat.json
```

新回执有独立取数时间，不替代原回执。

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_offerlead --output artifacts/analysis/city-resale-offerlead-20261214-repeat.json
```

回执 city-resale-offerlead-20261214-v1.json SHA-256：`57b7de69fbba80b4f803175e1d1208ea10985e6334cdc0a8a32c2cd0879aeb0c`。
