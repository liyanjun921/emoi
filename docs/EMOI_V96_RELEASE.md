# Émoi v96 本地集成检查点

标准版和清透版共用同一个后端、SQLite 和 API。清透版的覆盖以 Git 中的 `scripts/themes/emoi-v96-clear.patch` 为准。发布包状态为 PARTIAL，保留后续开发和演练使用的版本记录。未取得生产部署确认。

## SQLite 与数据保护

应用初始化时使用 `CREATE TABLE IF NOT EXISTS` 增加健康、外部内容研究和基金相关的六张表。世界书和能力授权沿用既有表。OB 回执和愿望、礼物的可选信息沿用既有 JSON 字段。迁移保留旧表、消息及附件引用，也保留 v96 新建的数据。v95 读取现有数据时，新应用的表继续留在数据卷内。

生产升级前先记录实际容器镜像及当前 Compose 配置。将旧镜像保留为独立固定标签，保存对应源码及原配置。使用 SQLite backup API 创建一致性快照，单独备份媒体文件，在副本完成完整迁移演练。从发布包根目录执行 `scripts/v96-preflight.sh /绝对路径/快照.db`，它校验包内文件和快照。生产容器构建与业务探针在目标服务器另行执行。

回滚脚本支持标准 `compose.emoi.yaml` 中挂载 `emoi_data` 命名数据卷的实例。先执行 `scripts/v96-rollback.sh --check /旧版源码目录 Compose项目名 固定的v95镜像标签`。恢复动作使用同一命令的 `--apply`，它检查当前挂载所用数据卷，切回保留的镜像并验证 `/readyz`。如果原服务使用其他 Compose 文件、绑定挂载、定制网络或复用容器，按实际部署配置在隔离环境演练恢复。常规回滚保留现用数据卷，避免丢失切换后有效写入。数据修复应先在数据库副本完成核对。

## 外部接入配置

| 功能 | 配置 | 验证方式 |
| --- | --- | --- |
| 淘宝 | 运行 API Loop 的进程配置 `EMOI_TAOBAO_MCP_SERVER`，值为现有 MCP 配置中的服务名 | 执行实际 `search_products`，确认页面来源及回执 |
| 小红书 | `EMOI_XHS_MCP_SERVER` 指向已授权、提供 `search_feeds` 的 MCP 服务 | 只读搜索，确认账号授权、笔记标题及链接来源 |
| 健康 | 私下设置独立 `EMOI_HEALTH_SYNC_TOKEN`，由已有设备桥向 `POST /emoi/health/mi-band/daily-batch` 发送经过授权的手环 7 日汇总 | 重复导入、断线恢复和真机数据核对 |
| 生图 | 现有图片 API 设置里有 OpenAI 兼容与 Gemini 原生两种线路，用自己获授权的专用密钥 | 按线路生成一张图，检查作品、历史和附件 |

健康和基金的模型摘要使用联系人独立授权。健康每项指标另有读取授权。应用无法访问已撤销的数据。基金估值使用手动录入、明确日期和来源的净值。

## 本地验证与重建

- `python tests/run_v96_sqlite_compat.py /v95独立工作树`
- `EMOI_CHROMIUM=/路径/chromium python tests/run_aions_phase_one_browser.py`
- `EMOI_CHROMIUM=/路径/chromium python tests/run_message_v93_browser.py`
- `python scripts/package_emoi_v96.py /产物目录`
