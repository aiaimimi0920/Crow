# NAS 定时 PostgreSQL 备份

先读 `backups/postgres/scheduled/cron.log`，再运行 `scripts/check-nas-postgres-backup-health.sh --env-file <现用配置>`。只有回执时间、文件类型和大小均通过才算健康；旧回执中的 `ok=true` 不能代替实时检查。默认阈值为 12 小时。

- `scripts/backup-nas-postgres.sh` 取非阻塞独占锁。Docker 分支把非 TTY 的 `pg_dump -Fc` 直接写入计划备份目录的私有暂存文件，不在容器内另留副本。主机和容器都需要 GNU `timeout`。导出和 TOC 校验分别限时，`CROW_BACKUP_TIMEOUT_SECONDS` 默认 1800，范围 1–7200 秒；Docker 客户端另留 30 秒收尾，inspect 限时 30 秒。
- `stage=dump` 或 `stage=toc` 的 `exit_code=124` 表示超时，137 可能是强制终止。命令失败时不更新成功回执、不轮换已发布备份。锁冲突时检查实际任务进程及其 FD、容器内命令和归档进度；不要删除锁文件或重启数据库。
- 确认旧任务结束、锁已释放、空间足够后，补跑可使用 `scripts/backup-nas-postgres.sh --env-file <现用配置> --no-prune`，随后执行健康检查。该参数只跳过本次裁剪，不改变日常保留策略。检查归档目录或用 `pg_restore --file=/dev/null` 读取整个归档均不等于隔离数据库恢复演练。
- 离线测试：`python -m pytest -q tools/test/test_scheduled_backup_workflow.py`。使用隔离目录和替身命令，不连接 PostgreSQL。
