# Émoi v103 与 AionsHome

## 来源和边界

沿用 v102 正式服配套的 AionsHome 原版服务，源码固定在 death34018-hue/AionsHome 的 53c090292ddd27316c687c52877defddfcc94ac6。保留原作者版权与 MIT 许可，见 backend/vendor/aionshome/LICENSE。原版桌面名称和 37 个图标来自 aion-chat/static/home.html 及它引用的原文件。构建脚本仅生成缩略图和查找表。使用已校验的上游源码目录、Pillow 和 Playwright 运行以下命令。

    python scripts/aionshome/sync_catalog.py /path/to/AionsHome /path/to/chromium

脚本核对上游文档清单。/whisper 和 /toys 使用同一份页面，composition-player 是音乐盒的内嵌组件。原版桌面之外有 57 条功能路径。业务页面、游戏、设备协议、模型设置与后台任务继续由原服务执行。Émoi 增加导航、只读摘要及选群导入适配，避免再实现一套业务。

## 操作

- 在全部应用搜索原版名、Émoi 名或路径。点开原版页面后返回刚才的列表。定位和蓝牙等依赖浏览器权限的功能可选独立打开。没有自动授权或启动设备。
- 从家庭动态、朋友圈、日记、备忘、心情、阅读、许愿池、礼物、厨房、例行、音乐站、娱乐室和相册展开原版记录。按需读取最多 20 条摘要，展开状态下从原版返回会重新读取。家庭摘要仅展示近 30 天原版时间线中前 100 条里的动态、日记和礼物。编辑走原版。不会把原版摘要回写给联系人或 OB。
- 在信息页点发起聊天、导入 AionsHome 群聊、从原版选群。只列普通群，预览后确认角色映射。沿用现有导入流程、原话去重与附件补导。系统事件和私聊不导入。一次最多 3000 条、8 MiB，每条最多 8 个原版站内附件、每件最多 5 MiB。预览最多尝试 32 个附件，并限制读取时间。超限、外链和未识别附件可通过原 JSON 流程分批补齐。仅有附件且附件不可用的消息会跳过。大群可用 scripts/export-aions-group.py 分包。
- 群聊是手动增量导入，没有后台双写。日记、书和私密备忘保留旧记录导入。原版和 Émoi 的角色、模型、权限及数据库相互独立。此版本不迁移账号绑定，不启动定时唤醒。

## 验收

在隔离测试环境运行 tests/test_aions_live.py、tests/run_aions_phase_one_browser.py 和 tests/run_message_v93_browser.py。线上使用 scripts/release_shared_v103.py 在副本演练，空闲后备份切换。只读核查登录后的 /emoi/aionshome/live 各来源与 /emoi/aionshome/groups，不打印正文。
