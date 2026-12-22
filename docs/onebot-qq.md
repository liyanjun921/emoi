# QQ 群聊接入

Émoi 使用 OneBot 11 的反向 HTTP 事件及 HTTP API。AionsHome 原版使用 QQ 机器人开放平台网关。Émoi 参考其分账号、群策略和限流设计，并通过独立页面管理这条连接。

## 服务器配置

给每个 OneBot 实例配置独立的 API 访问令牌和事件签名密钥。在 Émoi 数据卷里创建只对部署者和应用进程可读的 JSON 文件，文件可同时声明两个或更多实例。下面所有值均为示例。

```json
{
  "first": {
    "url": "http://onebot-first:5700",
    "trust_private_http": true,
    "self_id": "100001",
    "access_token": "REPLACE_WITH_API_TOKEN",
    "event_secret": "REPLACE_WITH_SEPARATE_EVENT_SECRET"
  },
  "second": {
    "url": "https://onebot-second.example.net",
    "self_id": "100002",
    "access_token": "REPLACE_WITH_ANOTHER_API_TOKEN",
    "event_secret": "REPLACE_WITH_ANOTHER_EVENT_SECRET"
  }
}
```

为 Émoi 服务设置 `EMOI_ONEBOT_BRIDGES_FILE=/data/onebot-bridges.json`。Compose 默认已有 `/data` 活卷，配置可保存在私有服务环境里。`trust_private_http` 仅用于自行管理的私有容器网络。反向事件的地址分别为 `https://ÉMOI域名/relay/emoi/v2/qq/events/first` 与 `.../second`。OneBot 需使用数组消息格式及与该实例匹配的 `X-Signature` 签名密钥。

在 Émoi 应用页进入 QQ 群聊，为每个桥绑定独立联系人。打开账号，创建允许的群号，并先选择“仅被点名时回复”。再到「设置 → 工具与能力」授权对应联系人的 QQ 发送和自主回复。主动接话还需在该群选择相应模式。手动发送只需要发送授权。

## 状态与记录

连接检查调用 `get_login_info` 和 `get_status`，同时核对配置中的 QQ 账号身份。反向事件的断线重连由 OneBot 实例处理，Émoi 会保留已入队任务并显示最近事件时间。只有 `send_group_msg` 返回消息编号时才显示发送成功。未建立连接的请求可以自动重试。已发出但未收到明确回执的请求保留为待核对，避免重发。

每条群消息按桥接、群号和 OneBot 消息编号去重。各账号历史和模型上下文隔离。模型仅接收该账号在本群的近期原话及群专用角色说明。私聊、全局世界书和私人 OB 不会自动进入 QQ 模型上下文。业主可勾选 1 至 8 条本群原话，在确认后写入绑定联系人的独立 OB 空间。

[OneBot 11 反向 HTTP](https://github.com/botuniverse/onebot-11/blob/master/communication/http-post.md) · [消息事件](https://github.com/botuniverse/onebot-11/blob/master/event/message.md) · [HTTP API](https://github.com/botuniverse/onebot-11/blob/master/api/public.md)
