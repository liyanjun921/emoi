# Émoi v98 · 密语时刻与日常共享

基线为 Émoi 57c4531f。v98 是本次补丁的标识，PWA 缓存为 emoi-v98-daily。

## 移植记录

[liyanjun921/AionsHome 的固定版本](https://github.com/liyanjun921/AionsHome/tree/062c713b7e0618164d489c293bd8af4179b89360/aion-chat) 使用 MIT 许可。作者 death34018-hue。保留 web/aionshome/LICENSE、backend/vendor/aionshome/LICENSE 和 web/aionshome/vendor/markdown-it.LICENSE.txt。

- 设备沿用 static/toy-* 三套页面、协议、控制器及原版测试。保留 Web Bluetooth 和 AionBle 接口。emoi-bridge.js 接替原站设备选择、授权、状态、预设和消息收发。设备预设保存在当前浏览器。ANKNI MX 需要支持 v3 的 Android 桥。
- backend/vendor/aionshome/toy_commands.py 提取 ankni_ai.py 和 svakom_ai.py 的提示及校验。backend/emoi_whisper.py、emoi_contacts.py、examples/api_loop.py 通过 Émoi 现有单进程和实时回复流传递当次授权。授权与会话、流、请求和本次开关绑定。服务端最多等待 90 秒。非停止指令还需要 30 秒内点按执行。禁止从历史消息恢复设备动作。
- 聊天室复用 chatroom-markdown.js、markdown-it、chatroom.js 的气泡分段及 memory.py 的双成员本地顺序判断。消息、群组、联系人和记忆仍由 Émoi 管理。外部 QQ 群继续单独授权。
- 生活动态沿用 family_events.py 的表结构。device_context.py 和 app_names.py 用于整理设备信息。workspace.py、emoi_reality.py、emoi_capabilities.py 和 emoi_contacts.py 负责写入、筛选和预览。现实感知按联系人分项开启，仅普通私聊使用。撤销会阻止后续注入，已发送的内容不会被追溯擦除。家庭动态有独立的共享范围。
- Android 1.2 测试端已接入原生蓝牙桥与环境采集，详见 android/reality-reporter/README.md。手机端须单独安装和授权。原站独立聊天服务及其后台任务未随本次移植安装。

## 本地回归

在完整仓库根目录、已安装项目测试依赖的 Python 环境和 Node 22 或更新版本下执行。

```sh
PYTHONPATH=tests:. python -m unittest test_daily_controls test_message_native_scenes test_aions_phase_one test_phase1_scenes test_phase1_qq test_phase1_capabilities test_message_v93 test_emoi_contacts_v2
for file in tests/aionshome/*.js; do node "$file" || exit 1; done
node tests/aionshome/run_control_dom.mjs
```

最后一项需可解析的 linkedom/worker，亦可通过 EMOI_LINKEDOM 指定独立 worker.js 的绝对路径（ES 模块 .mjs）。它使用模拟设备，不能验证蓝牙写入和实际停机。真实浏览器回归还需安装 Chromium，执行 tests/run_aions_phase_one_browser.py 和 tests/run_message_v93_browser.py。
