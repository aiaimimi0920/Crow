# 中长期消费贷款拆开后，少了七次误报，仍不足以识别止跌

2026-12-14 · [回放约定](CITY_RESALE_LOANPARTS_PROTOCOL_20261214.md) · [计算](../../../scripts/analysis/city_resale_loanparts.py) · [入口](../../../scripts/analysis/run_city_resale_loanparts.py)

沿用[相邻半年窗口](CITY_RESALE_TARGETSEAM_20261214.md)的口径复核：2022-01…2026-03 四城 204 行里，固定上次更新 D，两窗都错的 11 行都在北京。按前窗起点分别为 2022-01、06，2023-03…05，2024-06、09，2025-12…2026-03。四个相邻起点不等于四轮独立行情。

从[北京](https://beijing.pbc.gov.cn/beijing/132014/index.html)和[青岛](https://qingdao.pbc.gov.cn/qingdao/126163/index.html)分行核到 15 版人民币表和 92 份 PDF，共 686 个版内月份，含重复列。
[提取器](../../../scripts/analysis/run_city_resale_loanparts_source.py)以 0.01 亿元、万元分别核住户合计与短期、中长期及各自消费、经营分项，城内比较，不混单位。消费并非纯按揭。
北京 1 期、青岛 16 期路径日期晚于公告；用较晚者并排除同日。青岛同年可比历史列未变，北京 2026 年 3 月表修订了 1、2 月，5 月才可见，未倒填。
两地所有用到的月报均滞后两个月，**价格更新时没有更近的信用数据**。

|城市|初判 / 更新有新鲜表|同版满四列|D 判跌中实涨（初 / 更）|两时钟各救 / 误|更新可比较行 MAE 差（百分点）|
|---|---:|---:|---:|---:|---:|
|北京|13 / 14|9|3 / 3|1 / 2|−0.0719|
|青岛|90 / 90|67|2 / 3|2 / 15|+0.2288|

- 中长期消费增长、加速且超过经营加速才报涨。北京同合计完全一样，2025-08、11 误报，2026-02 才纠正一次。去 2025-12 及以后为 0 救 2 误，更新 MAE 反增 0.4915。2026-03 起点新年份内不足四列，不用旧表拼接。
- 青岛合计规则 2 救 22 误，只看消费是 2 救 20 误，加入经营对照后仍 2 救 15 误。救回的仅为相邻的 2021-01、02；改成同版两季比较，更新 0 救 13 误。
- 全期相对 D，四城初判 557 → 556、更新 575 → 574 / 700，外十二 1459 → 1446、1519 → 1506 / 1872。52 城两时钟均净 −14 / 8112，覆盖不变，去最佳两年均 −15，12 / 24 月区块命中差区间均低于零。简化同城 −13 / −12，另 16 城没有对应数据。更新虽高于修订 N 的 6704，增量来自已有 D，不采用。

独立用 lxml、xlrd / openpyxl、pypdf 核 107 份文章及原件摘要、日期和 686 × 7 个值。独立按整数价链复算各组两时钟、覆盖、幅度、分城、相位、间隔和区块，233 份输入和 480 份代码哈希一致。
源回执 city-resale-loanparts-source-20261214-v1.json，SHA-256 `169a351ea6c262279afcbb3ac88a61e6bcb4edb7534f20eddfdbc985b9be9112`，本次提取 2026-12-14 09:40:55 +08:00。
重提取用 python-calamine 0.5.4、PyMuPDF 2.2（MuPDF 1.28.6）、beautifulsoup4 4.15.0；按原件 URL 去分行路径（青岛再去 126163/），斜杠换连字符作为缓存名；含目录及文章。新提取时间不同须另行核验，模型回放使用已锁回执。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_loanparts_source --beijing $BJ --qingdao $QD --output artifacts/analysis/city-resale-loanparts-source-20261214-repeat.json
```

仅按历史公开日模拟，非前瞻核验。冻结留出及已发预测不动，实际取得时钟的前瞻准确率为 null。
复算需保留父回执、原始输入与代码版本，指定未占用的新路径。

```powershell
venv/Scripts/python -B -X utf8 -m scripts.analysis.run_city_resale_loanparts --output artifacts/analysis/city-resale-loanparts-20261214-repeat.json
```

回执 city-resale-loanparts-20261214-v1.json SHA-256：`1f9d68b33299b2c70958ac5b3eb271b5c5f9cc46c9a4611f3be771be18c4e9e6`。
