# 公开成交标签续验（2026-12-11）

## 结论

已实际取得并完整读取北京来源的 **318,851 条**普通二手成交候选，
覆盖 **4,035 个来源小区 ID**，交易日期为 **2002-06-01 至 2018-01-28**。
这次不再是只有数据卡、没有成交月份的候选，但**结构通过不等于严格回测准入**。

原 Crow 严格门禁准入仍为 **0 行**；没有调用真实数据拟合、基线评分或最终城市留出。
MAE、RMSE、MAPE 均为 **未计算 / null**，不是误差为零。
用户的非商业研究用途确认、独立回溯实验确认尚未收到，本报告不将其视为默认同意。

本轮只新增离线读取器、测试及证据，不修改采集服务、严格预测入口或既有门槛；
不重新扫描 PC2/NAS，不打开其他私有数据目录，不提交、不部署、不重启。
前一阶段的 PC2 未完成盘点仍未完成，见 `DATA_READINESS_20261211.md`，
本轮北京公开数据不能替代 PC2 全量统计。

## 实际下载来源与可复现版本

- 原发布者：Ruiqurm；数据集：Housing price in Beijing。
- 来源：`https://www.kaggle.com/datasets/ruiqurm/lianjia`，固定 version 2。
- 下载：`https://www.kaggle.com/api/v1/datasets/download/ruiqurm/lianjia?datasetVersionNumber=2`。
- 发布者数据卡声明：来自链家成交栏目，许可 **CC BY-NC-SA 4.0**。
  不用第三方镜像的 CC0、MIT 或 Apache 声明覆盖原发布者许可；
  此处记录发布者声明，不是对全部上游权利的独立认证。
- v1 发布于 **2018-03-18**；实际读取的 v2 发布于 **2018-07-07**。
  v2 发布说明明确 CSV 编码为 **GBK**，本轮严格按 GBK 解码，未改写原包。
- ZIP 大小 13,038,383 字节；仅有 `new.csv`，58,744,168 字节。
- ZIP SHA-256：`01c281215ecefec9396578d28c6d5c5d2c9cae5fc717e5f3afcb514afd7e6eb3`。
- CSV SHA-256：`34767df2c1174d60d133859fd8f93bb166f73b9d668654813b9f5a19a37dfd25`。

证据均位于本机 `artifacts/analysis/public-labels-followup-20261211/`：
原包、`kaggle-original-dataset-card.json`、下载回执
`beijing-kaggle-v2-receipt.json`、完整行级回执 `beijing-row-gate.json`。
最初的 `beijing-kaggle-v2-schema.json` 只是初步盘点，不与行级回执重复计数。

## 行级门禁结果

| 检查 | 结果 |
|---|---:|
| 实读数据行 | 318,851 |
| 必需列、完整日期、正有限价格/面积、来源链接与事件 ID 对应通过 | 318,851 |
| 不同来源事件 ID | 318,851 |
| 重复事件 ID / 额外重复行 / 冲突事件 ID | 0 / 0 / 0 |
| 来源小区 ID | 4,035 |
| 同一小区 ID 对应多个来源区代码 | 0 |
| 源结构校验后保留 | 318,851 |
| `totalPrice × 10000 / (price × square)` 偏离 1 超过 5% | 230 |
| Crow 严格训练准入 / 可评分留出样本 | 0 / 0 |

价格比值全量中位数为 `0.9999884479512882`。这只是单位一致性诊断，
不是币种/计价单位的独立认证；未据此自动转换价格或排除 230 行。
它们不应在后续实验中无说明地成为已核验标签。
目前解析器只做来源结构盘点，不宣称满足原产品的全部价格校验。

2017 年 1–12 月各有
4,418、7,543、8,601、2,060、1,554、1,740、2,418、2,579、3,160、2,632、3,016、3,496 行；
2018 年 1 月有 221 行。完整月份分布见行级 JSON。
日期覆盖不意味着每个小区每月有足量记录，也不意味着末月采集完整。
小区 ID 和事件 ID 都是源内键，不能冒充 Crow 核验小区或物理房产身份。
本轮未逐条打开 318,851 个来源链接；“链接对应”仅指 URL 结构与 ID 一致。

## 为什么还没有输出回测误差

1. **用途边界待确认。** 原包不是无限制商业复用数据。
   已询问本轮是否仅作非商业离线研究，不用于商业产品训练、部署或对外发布模型/原数据；
   尚无答复，没有代用户确认。
2. **缺少历史可得证据。** `tradeTime` 证明不了字段当时已经发布。
   全部交易早于首次已知公开版本；若把交易日填成 `available_at`，
   会把事后整理快照冒充历史实时输入。现有快照本身也没有发布后新的六个月目标链。
3. **缺少 Crow 映射和资产去重依据。** 未验证跨源小区映射、
   物理资产身份及映射自身的历史可得时间。不能仅凭源 Cid 接入真实训练入口。
4. **本数据不含已核验的同期法拍输入。** 即使获准做普通市场回溯，
   也不能由此证明法拍领先半年或 Crow 增益。

已另外询问是否接受明确隔离的“按成交时间滚动的回溯实验”。
若确认该研究用途及实验口径，可在独立脚本中先冻结时间起点、六个月目标、
每窗口最低样本量和简单基线，再进行训练折标准化与滚动评分；
训练标签须完整目标月结束，不能随机拆分，不能用全期均值等未来字段。
发布滞后只能列为假设，不能伪称历史证据；结果仅是该公开快照上的回溯误差，
不是严格实时验收、商业模型验收或最终四城留出结果。
**当前尚未编写或执行该拟合入口，也没有先看误差再选协议。**

## 其他公开路线与剩余缺口

本轮继续检索了政府目录、作者版本化发布和公开数据仓库，结果不是“全网不存在数据”的证明。
没有注册、购买数据、运行新爬虫或绕过下载限制。

| 候选 | 本轮核实到的内容 | 未解决问题 |
|---|---|---|
| Qichen Qiu，Figshare DOI `10.6084/m9.figshare.24173928.v1` | DataCite 官方元数据声明 CC BY 4.0，创建日 2024-08-07 | API 403，公开下载未取得有效文件；未证明与 Kaggle 同源同授权，不能将它的许可套到已下载包 |
| Zhu Chunwu，Figshare DOI `10.6084/m9.figshare.14398907.v1` | DataCite 官方元数据声明 CC BY 4.0，创建日 2021-04-11；描述为北京 2020-01 至 09 的二手成交价格和位置 | API 403、下载空响应；未实读逐笔日期和小区字段 |
| Kaggle `chengzhuzhang/transformed-beijing-housing-price-from-lianjia` | 保存了发布者数据卡，声明 Apache 2.0 | 描述为空，上游来源链不清；未下载，不以镜像许可认定复用合法性 |
| 公开城市统计、单时点小区数据及付费标签目录 | 可定位目录或元数据 | 城市聚合不替代小区真值；单时点无半年链；需付费/注册的未获取 |

两个 Figshare 的 DataCite JSON 和失败下载回执均保留。
同名 HTML 文件为 0 字节，不是有效网页快照。
未读取上海、佛山、金华、淮安的最终留出标签，未消耗留出 receipt。

## 本地验证与复现

新增读取器 `scripts/analysis/inspect_beijing_labels.py`：
固定原包及成员 SHA-256、限制大小、不解压、不执行来源代码；
输出仅限项目 `artifacts/analysis/`，已有证据拒绝覆盖。
来源 GBK 仅用于读取；新增代码、测试、报告和 JSON 为 UTF-8 无 BOM。

从仓库根使用已保存原包复现，换用新的输出文件名：

```powershell
venv/Scripts/python.exe -B -m scripts.analysis.inspect_beijing_labels `
  --archive artifacts/analysis/public-labels-followup-20261211/beijing-kaggle-v2.zip `
  --output artifacts/analysis/public-labels-followup-20261211/beijing-row-gate-rerun.json
```

| 检查 | 本轮结果 |
|---|---|
| `pytest tests/analysis/test_public_beijing_labels.py -q -p no:cacheprovider` | 18 passed |
| `pytest tests/analysis/test_temporal.py tests/analysis/test_final_holdout_gate.py -q -p no:cacheprovider` | 23 passed |
| 新增两文件 Ruff check / format check | 通过 |
| `effective-code-lines.mjs --mode ratchet` | 1,911 个文件；通过，详见本轮 JSON |

以上 41 个测试验证读取器、时间泄漏防线和最终留出门禁，不是 41 个房价预测样本，
不包含真实数据模型验收。行数检查器自身源码未变，复用前阶段 19 项检查器测试通过记录，
不将其称为本轮新执行。没有运行无关全历史、桌面或部署测试。
基础 HEAD 仍为 `f48c2147122035401024f53b5f46f30e96550dbd`，工作树非干净；
本轮读取器 SHA-256 为 `b528c5891f8d79c629f8149dec3a62051e74b2d77de9bd3e20825f699329dcf4`。
机器可读结论见同目录 `readiness-summary.json`；收口摘要见 `closure-checks.json`。
