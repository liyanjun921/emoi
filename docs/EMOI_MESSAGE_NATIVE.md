# Émoi Message 第一批原版移植

基线为 Émoi `252f55b14206114fcdc73400acb80354206ecf7f`。来源为 [AionsHome 062c713](https://github.com/liyanjun921/AionsHome/tree/062c713b7e0618164d489c293bd8af4179b89360/aion-chat)，版权归 death34018-hue，保留 [MIT 声明](../backend/vendor/aionshome/LICENSE)。

## 复用范围

* 将原版 `intimacy_skill.py` 和 `data/intimacy_play_pool.json` 原样放入 `backend/vendor/aionshome/`。Message 按会话类型调用原版私聊或三人群聊抽卡逻辑。角色首次发言使用整卡，之后按本轮已有回复切换到原版简短提示。界面展示“已回复”或“待回复”，不把请求发出当作角色已读。
* 复用 `static/chatroom.js` 的 `renderIntimacyPreviewCard`。在 Message 的会话详情或加号菜单进入亲密玩法。三人群可以在 Émoi 日常卡与原版间选择，私聊使用原版。只有明确抽卡后才注入本轮提示。
* 使用 Émoi SQLite 现有状态、历史、换卡队列与版本校验，避免同时写原版进程内会话和独立 JSON 状态。原版数据放在包内，部署时需包含 JSON。普通消息与每轮玩法分开构造模型上下文。历史仍保存在本地服务数据库，发言时所选模型会收到本轮内容。
* “陪伴与社交”打开现有约会、礼物、心愿、密语设备、QQ 和朋友圈页面。本批没有替换这六项的后端，也没有启用自动设备操作。Chatroom 整体迁移、原生设备控制和各外部服务仍待单独联调。

## 验证

从仓库根目录运行以下命令。后端测试使用临时数据库和替代模型响应。浏览器测试使用测试接口。正式发布前需另测真实模型、设备和已有数据副本。

```sh
PYTHONPATH=tests:. python -m unittest test_message_native_scenes test_aions_phase_one test_phase1_scenes test_phase1_qq test_phase1_capabilities test_message_v93 test_emoi_contacts_v2
python tests/run_aions_phase_one_browser.py
```
