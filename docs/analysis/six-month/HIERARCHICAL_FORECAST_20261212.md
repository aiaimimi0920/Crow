# 小区、区、城市三级信号：同一批预测上的离线对照

2026-12-12 · 仅训练四城研究。结论：**先保留同区信号作为主候选；同城其他区作为独立对照，不默认推广。**
历史汇总上城市层增加的 974 个背景信号中，971 个来自温州。新增符合严格要求的近期
普通二手成交标签为 0，真实 MAE、WAPE 和中位绝对百分比误差均未计算。

## 一、真实归档只回答“有没有足够的法拍记录”

沿用[上轮的范围和日期边界](FORECAST_DESIGN_20261212.md)：已有 2021–2025 年 60 个月末
统计，分母是六个月内出现过法拍的原始地点键与月末的组合。一个地点可能出现多次。
同区要求排除自身后仍有至少 3 个地点在两个窗口都出现。同城要求排除目标区后仍有
至少 2 个区，每区各有至少 3 个配对地点。两个条件可以重叠，不能简单相加。

| 城市 | 活跃地点×月末 | 同区支持 | 同城其他区支持 | 两者并集 | 相对只用同区新增 |
|---|---:|---:|---:|---:|---:|
| 北京 | 4,508 | 215 | 0 | 215 | 0 |
| 武汉 | 6,260 | 3,269 | 3 | 3,272 | 3 |
| 温州 | 8,798 | 5,565 | 1,156 | 6,536 | 971 |
| 宜昌 | 428 | 0 | 0 | 0 | 0 |
| 合计 | 19,994 | 9,049 | 1,159 | 10,023 | 974 |

按月内未知交易日的保守计数，背景支持从 **45.26% 到 50.13%**，增加 4.87 个百分点。
单看 2025 年是 2,720 → 3,325 / 4,859。把目标地点两个三月窗各至少三笔的情况也并入，
五年共有 10,051 个组合满足至少一种条件。上述计数不认证地点映射、物理资产、成交履约
或历史可得日，也未要求普通市场成交。它们**不是实际可报价比例、独立样本数或误差改善**。
城市层的“新增”指两个保守集合的差，不是未知日期所有分配下差值的数学下界。

输入 `artifacts/analysis/crow-community-month-v1.json` 与上轮 SHA-256 一致。
本次计数回执 `artifacts/analysis/auction-density-20261212-hierarchy-v1.json`，
含城市、年度、阈值及读取器哈希。不重扫原归档，不取月汇总价格训练。

## 二、研究入口：五组同行比较

`scripts.analysis.run_hierarchical_forecast` 使用独立协议 `crow-hierarchical-paired-v1`，
不修改原 `evaluate`、模型文件或留出流程。不是五个不同样本集，也不是层级贝叶斯或部分池化。
目标仍为六个日历月后该小区普通二手实际成交单价中位数（元/㎡）。

| 组 | 输入增量 | 所回答的问题 |
|---|---|---|
| A_unchanged | 直接返回近三个月普通成交单价中位数 P | 不变价基准 |
| B_market | 普通市场趋势、笔数、面积及缺失标记 | 市场历史比不变价好多少 |
| C_local | B 加目标小区法拍折价、趋势、数量、面积、用途未知比例和缺失标记 | 本小区法拍的增量 |
| D_district | C 加同区其他小区的配对趋势、配对小区数和缺失标记 | 同区背景的增量 |
| E_city | D 加同城其他区的趋势、合格区数和缺失标记 | 排除本区后还有多少增量 |

- 两个连续三月窗各需至少 3 笔普通成交；没有锚点不报价。B–E 均以 Ridge 预测
  `log(Y/P)`，惩罚 10，截距不惩罚，输出 `P × exp(预测值)`。不按法拍支持筛掉任何一组样本。
- 法拍先按预测日过滤交易和可得日，同一物理资产在六个月中只留最近一次。
  本小区两窗各至少 3 笔才有趋势；六个月合计够 3 笔不等于能估趋势，另有
  `auction_trend_missing`。C 到 E 共用此版本，不跟旧 C 跨协议比较。
- 对每个两窗均有法拍的小区，计算两窗单价中位数的对数差。同区排除目标小区后按小区
  等权取中位数；城市排除整个目标区后，对其他合格区的区内中位数再等权取中位数。
  不按拍品量加权，不复用本区以制造城市支持。支持数取 `log(1+n)`。
- 缺失法拍折价、面积及各级趋势用本折训练可观测值均值填充，另带缺失标记。
  只用本折训练数据标准化；训练全缺或常数列不外推。没有趋势不等于零涨幅。
- 训练标签按每次拟合日重建：目标月须结束，届时至少 3 笔可见。迟到的第 4 笔只能
  影响后续拟合，不得倒改此前训练成员。最终评分仍要求目标月已结束且所给版本内
  该月全部标签截至 `--as-of` 可得；不足则保留预测但不评分。只支持不可变输入版本，
  冲突版本拒收；不能据此认定供应方已完整发布。每折记录成员及标签摘要。
- 每折只用一个共同评分集合。报告整体、各月、各城和三层趋势可用性组合的样本数、
  MAE、WAPE、中位绝对百分比误差，以及相邻组 MAE 差（负值代表新组更好）。
  等月、等城平均只统计可评分组，并附组数。相邻月份半年跨度重叠，不作独立显著性推断。

## 三、合成验证与复跑

本次回执 `artifacts/analysis/hierarchical-forecast-20261212-synthetic-v1.json`，
标记 `synthetic_pipeline_test_only`。6,240 笔合成交易、19 个起点构造 1,102 个样本；
2024-07 至 2024-12 六个月末各预测 58 行，共 348 行。每组按月计分数相同：
58、58、58、49、49、50，共 322 行，另外 26 行未评分。三层趋势的 8 种有无组合均覆盖。
这只能验证缺失、时间隔离、模型比较与汇总路径，不能挑选真实赢家。

从仓库根执行，输出须为新文件：

```powershell
venv/Scripts/python -B -m scripts.analysis.auction_signal_coverage --aggregate artifacts/analysis/crow-community-month-v1.json --output artifacts/analysis/auction-density-20261212-hierarchy-v2.json
venv/Scripts/python -B -m scripts.analysis.run_hierarchical_forecast --demo --output artifacts/analysis/hierarchical-forecast-20261212-synthetic-v2.json
venv/Scripts/python -B -m pytest -p no:cacheprovider -q tests/analysis/test_hierarchical_forecast.py tests/analysis/test_paired_auction_context.py tests/analysis/test_auction_signal_coverage.py
```

非演示时以 `--input` 替代 `--demo`，同时给 `--origins`、`--cutoffs`（逗号分隔的 ISO 日期）
及 `--as-of`。每个月最多一个拟合日，须包含在起点中。只接受 `artifacts/analysis/` 下
**事先分离好训练城市**的文件；真实交易仍需[核验映射封装](COMMUNITY_JOIN_BOUNDARY.md)。
不要传入含留出的混合文件，拒收不是读取隔离。无 `--holdout` 选项，不消耗留出回执。

## 四、国内免费数据复核

沿用[近期、免费、许可明确的要求](RECENT_PUBLIC_LABELS_20261211.md)。这次把几条元数据
线索核到文件结构或原始链接，不因开放平台的许可登记就假设上游数据也已获授权。

- Chen, Gao，[Zenodo 15706139](https://zenodo.org/api/records/15706139)，2025-04-11 发布，
  登记 CC BY 4.0。实读 `home_data.csv` 表头：标题、地区、位置、具体位置、resblock 标签、
  均价、总价、类型、室厅数、面积。**没有成交日期字段**，也未证实为成交而非房源信息。
  只检查表头，未打开数据行。
- Zhu Chunwu，[Figshare 14398907](https://api.figshare.com/v2/articles/14398907)，
  [DataCite v1](https://api.datacite.org/dois/10.6084/m9.figshare.14398907.v1) 登记 CC BY 4.0。
  数据卡声明北京 2020-01 至 09 二手成交。内存核验公开 CSV（file 27522383）3,118,956
  字节，MD5 `51d5b8fbaf6a239e2b4350c226d8e434` 与平台一致。表头是
  `OBJECTID,DealYear,DealMonth,UnitPrice,WgsLat,WgsLng`。有年月，但无交易日、精确小区键、
  已核物理资产键或历史发布版本，且不近期。不把坐标近邻当作小区，不训练。
- [Figshare 24173928](https://api.figshare.com/v2/articles/24173928) 唯一条目
  `is_link_only=true`、大小 0，直指旧 Kaggle 来源，不是独立副本或新授权。
- [北京看板](https://github.com/muziyongshixin/beijing-housing-dashboard) README 仍说明
  免费部分截至 2025-08-31，之后记录受控；本次 GitHub 仓库 API 的 `license` 为 null，
  不能推断取得成交数据复用权。[经管之家帖子](https://bbs.pinggu.org/thread-16386539-1-1.html)
  虽列交易日期、小区、单价等字段，未确认可免费、获授权使用。本次未取其明细。

下一步优先验证有版本记录的普通成交与训练城小区映射交集，先看武汉、温州同区信号，
再单列温州城市层对照；北京、宜昌保留并报告缺口，不换城、不放宽阈值。
