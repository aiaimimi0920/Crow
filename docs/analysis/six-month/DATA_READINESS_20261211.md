# 六个月房价预测：真实数据就绪验收（2026-12-11）

## 范围与口径

本次只做获准归档的只读盘点与离线验收，不更改采集服务、数据库、运行配置、
浏览器或认证资料；不提交、不部署、不重启。新增内容仅为离线审计脚本、回归和报告。
基础 HEAD 为 `f48c2147122035401024f53b5f46f30e96550dbd`，工作树已有其他未提交改动，
不能仅用该 HEAD 复现读取器；本轮 JSON 回执记录实际模块及脚本 SHA-256。

**收口结论：数据未就绪；NAS 盘点完成，PC2 全量盘点超时未完成。**
已自行筛查公开标签，实际读取温州 2,794 行，但其逐笔成交月份缺失，
严格准入普通成交标签仍为 0。本轮不产出真实预测误差或准确率。
PC2 未确认项保留为未知，不用 NAS 结果或前轮本地快照替代。
机器可读汇总及证据摘要索引：
`artifacts/analysis/data-readiness-20261211/readiness-summary.json`。

数据边界依据既有 `VERIFICATION.md` 中的 worker-final 接入路径：

- PC2：`/srv/data/fapaifang-worker/output/nodes/pc2/` 下的
  `detail_analysis_worker`、`detail_analysis_worker_2`、
  `detail_analysis_worker_3`、`detail_analysis_worker_4`。
- NAS：`\\192.168.15.200\home\project\project\FPFData\output\detail_worker`。
- 仅打开上述根下直接数字拍品目录中的 `final.json`；不递归其他层级，
  不打开 selected/extracted 半成品、
  数据库、其他共享目录或普通成交留出工作表。不新增共享、凭据、服务或同步。
- PC2 使用现有 `lan-linux` SSH，在 Python 内存中执行读取器，未写入远端代码、
  缓存或结果文件。NAS 由本机 C: 上的 Python 读取。报告与清单均保存在本机仓库。

**交易月份来自记录交易字段，不来自文件时间或目录名。** `是否成交=true` 仍只是
既有归档代理，不证明尾款支付、裁定或最终履约。原始城市/区/小区文本键不是
经过核验的真实小区实体；拍品 ID 去重也不是物理房产去重。

## 门禁

1. `final.json` 必须完成，完成标记不能冲突，数字父目录与拍品 ID 必须一致。
2. 八城固定：训练北京、武汉、温州、宜昌；最终留出上海、佛山、金华、淮安。
   不为凑样本换城，也不把广州纳入本次冻结实验。
3. 预览沿用 `_snapshot_row`：成交代理为真、日期不在未来、城市/区/原始小区、
   正单价/面积有效；明确非住宅、部分产权与单价不一致等拒收。
4. 源内拍品重复先折叠；预览字段冲突的整个拍品排除。不同源和不同物理房产不猜测合并。
5. 严格模型输入另需 `crow-six-month-curated-v1`、经证据核验的小区映射、
   真实资产身份、字段历史可得日和适用来源/复用依据。原始预览行不自动晋升。
6. 普通二手标签必须是实际成交而非挂牌/评估/法拍价格，具有逐笔成交月份；
   目标为六个日历月后的小区月中位单价。每个目标月至少 3 笔，
   当前/前期两个三个月输入窗口各至少 3 笔。
7. 训练只使用相应滚动截止日已可得且完整目标月已结束的标签；
   小区映射依据晚于预测日时不能回填。合格前不拟合、评分或消耗最终留出回执。

## PC2 盘点未完整：不能报告全量最新月份与重复数

失败回执：`artifacts/analysis/data-readiness-20261211/pc2-incomplete.json`。
前置顶层只读枚举与最后一次读取进度如下；两者是分时观察，不能相减推导稳定的缺失数。

| 根目录 | 前置数字拍品目录数 | 最后一次实读完成记录进度 | 结束状态 |
|---|---:|---:|---|
| `detail_analysis_worker` | 80,924 | 77,486 | 逐文件读取阶段结束 |
| `detail_analysis_worker_2` | 72,443 | 68,992 | 逐文件读取阶段结束 |
| `detail_analysis_worker_3` | 73,360 | 未知 | 索引中超时 |
| `detail_analysis_worker_4` | 52,836 | 未读取 | 未进入 |
| 合计 | 279,563 | 已报告完成读取 146,478 | **非全量验收通过** |

最后一次使用 4 路有界 I/O、每批 1,024 条，在原定 3,600 秒本机预算内，
远端 3,570 秒 alarm 触发
`TimeoutError: read-only inventory time budget exhausted`，
SSH 与本机入口以状态 1 退出。退出后于 2026-12-11 15:54（Asia/Shanghai）
回读确认本轮 PID `4051714` 已不存在，`pc2-final.json` 未生成。
未停止或重启采集服务。

当前读取器只在全程完成后写最终统计，因此进度中的 146,478 行
**没有随完整清单及聚合统计落盘**；不能从进度重建源快照或复验全量门禁。
PC2 最新成交月份、小区覆盖、源内拍品重复、八城预览通过/拒收数均为
**未知 / null**，不是 0。原始归档本轮晋升为严格模型输入的行数为 0，
这仅表示未准入，不是宣称所有 PC2 记录均已审完且不合格。

此前递归索引、顺序 stat 和顺序读取的三次尝试分别因耗时取消或超时；
只终止核对过身份的本轮审计 PID `4004822`、`4017877`、`4033689`，
均未产出完整 PC2 回执，不与最后一次进度合并计数。
本轮不再重复启动全量扫描；若后续继续补齐 PC2，需要分阶段持久化进度和
与盘量相符的只读预算，保留原始门禁，不把这次失败记录改成成功。

## 已完成的 NAS 归档盘点

最终回执：`artifacts/analysis/data-readiness-20261211/nas-final.json`，
读取时间为 2026-12-11 14:54:25–14:54:26（Asia/Shanghai）。
`status=inventory_complete_not_model_ready`，`errors=[]`。

| 门禁/观察项 | 行数或结果 |
|---|---:|
| 数字拍品目录 | 201 |
| 缺 `final.json` 的目录 | 1 |
| 实读 final / 完成记录 | 200 / 200 |
| 城市覆盖 | 广州 200 |
| 原始区/小区或地段文本键 | 115 |
| 最新交易字段月份 / 成交代理月份 | 2026-05 / 2026-05 |
| 源内不同拍品 ID | 200 |
| 重复 ID / 额外重复行 / 冲突 ID | 0 / 0 / 0 |
| 冻结八城外拒收 | 200 |
| 八城预览去重行 / 当前特征候选 | 0 / 0 |
| 严格准入法拍行 / 普通成交标签行 | 0 / 0 |

其中 2026-03、04、05 分别有 4、9、3 条成交代理记录。
因此，获准 NAS 归档确有晚于前轮本地可用记录月份 2026-02 的法拍记录，
但它们全部位于冻结八城之外，不能证明八城已有更新的合格输入。
此处“115”只是原始文本键覆盖，不是已核验小区数。
对比依据为本日更早的
`artifacts/analysis/community-mapping-20261211-101649/current-archive-preview.json`
中的 `latest_usable_auction_date=2026-02-28`，不是 PC2 的全量最新月份。

逐文件清单摘要：
`5e19ec9357a5376bfdddb53ad7a151f705dbe598743734b65706268dc27e9de8`；
最终 JSON SHA-256：
`064570d59215653e6d2a91c23ffb3e3e17a56d430c634efa6dfc00cff794c25a`。
旧 `nas-v2.json` 与最终回执的输入清单摘要一致，不把两次观测相加计数。

## 复现

审计器：`scripts/analysis/auction_readiness.py`；
入口：`scripts/analysis/run_data_readiness.py`。

从仓库根执行，输出路径必须位于 `artifacts/analysis/`，已有文件拒绝覆盖。
以下命令使用新目录；实际执行参数及读取时间另保存在每份 JSON 的 `execution` 中：

```powershell
$out = "artifacts/analysis/data-readiness-rerun-" + (Get-Date -Format "yyyyMMdd-HHmmss")
venv/Scripts/python.exe -B -m scripts.analysis.run_data_readiness `
  --source-name pc2-four-authorized-workers --ssh lan-linux `
  --root /srv/data/fapaifang-worker/output/nodes/pc2/detail_analysis_worker `
  --root /srv/data/fapaifang-worker/output/nodes/pc2/detail_analysis_worker_2 `
  --root /srv/data/fapaifang-worker/output/nodes/pc2/detail_analysis_worker_3 `
  --root /srv/data/fapaifang-worker/output/nodes/pc2/detail_analysis_worker_4 `
  --output "$out/pc2.json"
venv/Scripts/python.exe -B -m scripts.analysis.run_data_readiness `
  --source-name nas-authorized-detail-worker `
  --root //192.168.15.200/home/project/project/FPFData/output/detail_worker `
  --output "$out/nas.json"
```

上面的 PC2 命令可复现相同读取逻辑，但默认一小时预算本轮未能完成；
失败尝试没有最终 `execution`/输入清单，应以 `pc2-incomplete.json` 为准，
不能将上述复现入口表述为“全量盘点已通过”。

逐文件清单包含来源根索引、相对路径、字节数和 SHA-256；总清单另有摘要。
读前/读后检查单文件元数据，每个根在扫描前后检查文件成员是否变化。
直接数字拍品目录没有 final 的数量单列；发现非数字子目录则不进入，并将盘点标记为不完整。
这不是跨文件事务快照；源继续写入时应查看 `errors`，不得把不完整盘点当成完整通过。
只保存清单和统计，不复制成交明细、价格或完整地址。重复运行反映新的观测日，
不得借重跑伪造历史可得时间。

本轮保留实际读取器和回归的源码快照
`artifacts/analysis/data-readiness-20261211/reader-source-snapshot.zip`，
共 11 个文件；同名 `.json` 区分原始文件摘要与执行时 UTF-8/LF 摘要。
ZIP SHA-256：
`79cbc70060e90310cd8eb73fe9ec5e294605d1c408c9e84c237628e8ab0710ff`。
它用于核对已有脏工作树下的实际版本，不等于提交、可安装产物或部署包。

## 普通二手标签与复用边界

用户随后明确：没有其他私有数据，需要自行寻找数据。本轮据此另外检索公开政府目录、
作者版本化发布及公开数据集，只下载了标注 CC BY 4.0 的温州作者发布包；
没有创建账号、购买权限、联系第三方或打开其他私有目录。能读到法拍归档，
不等于拥有把其他平台数据当普通二手成交标签复用的授权；归档中的
`transaction_price`、`市场评估价`、`currentPrice` 都不能因此改标为 `kind=resale`。

本轮公开来源筛查记录见
`artifacts/analysis/data-readiness-20261211/public-source-screening.json`。
其中保存原始来源 URL、读取方式、声明的许可、实际读取与仅元数据观察的区分及拒收理由。

| 候选 | 本轮实际证据 | 进入标签门禁 | 明确阻塞 |
|---|---|---:|---|
| 温州作者 Zenodo v1.0.0，DOI `10.5281/zenodo.15665838` | 实读 2,794 行，2,793 个不同全行，完全相同额外行 1；发布包声明 CC BY 4.0 | 0 | 缺成交日期、小区、资产/事件 ID；不能用 2020-03-18 采集日替代成交月 |
| 北京公开成交看板 | 发布者 `meta.json` 声明 445,034 行、7,945 个小区键，2018-04-04 至 2025-08-31；未下载成交库 | 0 | 未确认适用数据复用许可；仓库 API 的 license 为 null；缺历史可得证据，原始交易没有地址/坐标 |
| Kaggle Ruiqurm / Housing price in Beijing | 数据卡有 `tradeTime`、`Cid`、原交易链接，声明 CC BY-NC-SA 4.0；未批量下载 | 0 | 非商业/相同方式共享条件不能自动视为无限制产品使用；尚无历史可得性与 Crow 身份映射证据，旧快照本身不足以构成之后的滚动目标链 |
| 北京政府存量房交易目录 | 官方目录称 10,000 条、2026-06-17 更新；只读目录 | 0 | 已声明字段没有价格或成交月；实际下载/API 需注册，未注册或调用 |
| 既有武汉 Figshare v1 | 本次公开页/API 403；只读既有报告 | 0 | 没有新的原文件/许可核验，原有时点与实体阻塞未消除 |

温州发布包为 31,032 字节，已核对发布者 MD5，保存原包而不执行其中 R 代码。
实际 CSV 字段为 `y,x1,...,x11`；`program.R` 将其命名为单价、城区、卧室数、
卫生间数、总楼层、所处楼层、建筑面积、房屋朝向、装修、是否邻近公交、
一公里内中学数、是否邻近医院，无交易月份或小区身份。
论文称 2,799 个观察值，发布包实际 2,794 行；不擅自认定同一版本。
完全相同行不是已证实的同一套房重复，未据此推断物理资产。
2025-06-15 发布也不认证其字段在 2020 年已经可得。

温州复现：

```powershell
venv/Scripts/python.exe -B -m scripts.analysis.inspect_wenzhou_release `
  --output-dir artifacts/analysis/wenzhou-public-new-run
```

原包与回执在 `artifacts/analysis/data-readiness-20261211/wenzhou-public/`；
原包 SHA-256：
`cb1c699d0037e560c4c1bd002946f9f4dcd39001bf131418fbdee5ebe9e73220`。
发布者许可声明不等于独立认证全部上游权利，也不替代交易语义和时间字段验收。
北京公开看板的逐笔数据库、分片及受控新数据均未下载。直接获取 GitHub 元数据的
本机请求遇到 `403: rate limit exceeded` 后未绕过；对应判断来自已读的公开页面/API
工具结果，不声称本机保存了完整北京交易快照。

仓库此前记录的其他外部候选仅作背景，**不是本轮重新读取和核准的标签行数**：

- `WUHAN_LABEL_READINESS.md` 及旧 JSON 记录武汉 Figshare 候选 10,625 行，
  交易日期 2016-02-29 至 2020-05-05，许可记录为 CC BY 4.0。
  本轮没有重新打开其原始工作簿，公开页/API 复核被 403 阻断，
  不能把这个旧数字算入本轮门禁。
  已有明确阻塞：没有可靠区/小区 ID/原成交 URL；2021-04-27 的首次已知公开快照
  晚于其所有目标月，不能独自组成严格实时可得的先训练后测试链。
  旧报告中的 9 组半年配对、1 组目标月至少 3 行都只是未核实体的名称候选。
- `H4M_LABEL_READINESS.md` 记录旧北京候选缺逐笔成交日期，且数据复用许可未澄清。
  本轮没有重新下载或读取，不以建筑年份猜成交月份。
- 用户已确认没有其他私有数据；仍未扩大私有目录扫描。
  公开检索是定向筛查，不是“全网不存在合格数据”的证明。

## 重新开启真实回测所需的最小证据

1. 在明确获准路径中提供实际普通二手成交记录及覆盖数据的许可/授权依据，
   包括逐笔交易月份、价格与单位、来源事件 ID，而不是挂牌、评估价或法拍成本估计。
2. 提供真实资产去重依据、地址或来源小区 ID 支持的核验映射，
   并记录映射证据自身的可得时间；不能把当前 `community_stable_key` 或裸同名当作认证。
3. 提供法拍字段与训练标签在每个历史预测截止日前已可得的证据，
   并覆盖足够的前后两个三个月窗口及六个月后的目标月。交易时间不能替代可得时间。
4. 数据满足后，才预登记滚动起点、截止日、标签成熟截止和简单基线，
   使用同一批目标对照模型与基线，并报告每折训练/预测/可评分样本数及误差。
   若动用最终四城留出，须先冻结协议并沿用唯一 receipt 门禁。

本轮不通过放宽上述条件、借合成数据、改城市或回填时点制造准确率。

## 回测与验证回执

**数据未达到严格回测门禁。** 本轮未形成可准入的普通二手成交标签，
严格训练样本、可评分留出样本均为 **0**。没有调用模型训练、时间滚动评分或
简单基线评分，也没有打开或消耗最终四城留出 receipt。
MAE、RMSE、MAPE 等误差均为 **未计算 / null**，不是误差为 0，
更不是“真实预测准确率通过”。

本轮只验证审计器的读取、排除、重复计数、远端内存执行一致性和公开包结构读取：

| 检查 | 结果与边界 |
|---|---|
| `venv/Scripts/python.exe -m pytest tests/analysis/test_archive_readiness.py tests/analysis/test_public_release_inventory.py tests/analysis/test_source_records.py tests/analysis/test_current_input.py -q -p no:cacheprovider` | 25 passed；合成夹具验证工具契约，不是房价预测样本 |
| 新增 Python 脚本/测试的 Ruff check 与 format | 通过；不是全仓格式化 |
| `node --test scripts/tests/effective-code-lines.test.mjs` | 19 passed |
| `node scripts/effective-code-lines.mjs --mode ratchet --json artifacts/analysis/data-readiness-20261211/effective-code-lines-accepted.json` | 1,909 个文件，violations / warnings 为空；生成脚本单列，不宣称全仓每文件均少于 500 行 |
| 读取器源码快照回核 | 11 个文件与当前源码摘要一致；NAS 执行模块和 runner 摘要匹配快照 |
| 最终本地文件检查 | 新增文本 UTF-8 无 BOM、JSON 可解析、证据摘要回核、定向 `git diff --check` / `git status`；详见 `artifacts/analysis/data-readiness-20261211/closure-checks.json` |

上述测试均在本轮执行，收口复用未改变输入的结果；随后只补报告，
不以重新空跑刷新通过数字。未运行全历史、桌面、security、部署或真实模型回测。
源码、测试和本报告共 6 个新增未跟踪文件；证据位于被 `.gitignore` 忽略的
本机 `artifacts/` 中。原有工作树改动保持不动，本轮未 commit / push / deploy。
