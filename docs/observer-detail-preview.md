# 观察台：地区目录与跨机正文

`GET /api/collection/regions?stage=…&view=catalog` 只返回可选地区；归档排除、地区覆盖与排序和完整地区接口一致。桌面先显示可选目录，再异步补齐原接口的进度。目录中的“进度待更新”不代表未采集。目录不改变地区完成条件；旧客户端仍可直接请求完整结果。

NAS 本地或既有共享根找不到详情 HTML 时，只有路径形如 `/data/output/nodes/pc2/detail_worker[_2|_3]/<条目>/detail.html` 才走 PC2 读取。未配置跨机读取时保留原行为。它不重抓、不转交 Cookie 或采集凭据，也不复制整个目录。连接失败和文件不存在是两种不同的结果。

PC2 使用 `ops/pc2-linux/crow-detail-preview.socket.in`、`crow-detail-preview@.service.in` 与 `detail_preview.py`。为模板填写本机 LAN IP、NAS 单一来源 IP、专用端口、只读数据根与安装目录。防火墙只允许 NAS 到此端口；不要开放整个子网或转发公网。服务按请求启动，以动态非特权账户运行，最多 8 个连接，每次不超过 100 万字符。固定文件名、逐级禁止符号链接，不接受任意文件路径。

两端各自生成私钥，使用独立 CA 签发带正确用途的服务端和客户端证书；服务端证书 SAN 必须匹配配置地址。NAS 在 `/data/secrets/crow/detail-preview/` 下放置 `client.json`（`host`、`port`）、`client.pem`、`client.key`、`ca.pem`；PC2 只持有自己的私钥、服务端证书与 CA 公钥。私钥不纳入镜像或 Git。轮换时重新核对证书期限、主机名、无客户端证书被拒，以及真实条目在两端的正文摘要一致。

回退顺序：先回退 NAS API 到保留的旧容器；需要停用 PC2 读取时仅 `systemctl disable --now crow-detail-preview.socket`，再按唯一标记 `Crow NAS detail preview mTLS` 撤回该专用放行规则。不要覆盖主机整个防火墙配置、重启采集工作进程、移动原始文件或修改数据库。
