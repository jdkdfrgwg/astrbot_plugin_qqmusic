# QQ点歌 - AstrBot 插件

基于 [慕名API](https://xiaoapi.cn/?id=yy_sq) + [oiapi 音乐卡片签名](https://oiapi.net/doc/id/78.html) 的 QQ 音乐无损点歌插件。

## 功能

| 功能 | 说明 |
|------|------|
| `/qq点歌 <歌名 歌手> [序号]` | 搜索并直接播放 |
| `/qq搜歌 <歌名>` | 搜索列表，交互选歌 |
| 音乐卡片 | oiapi 签名 → AstrBot Json 组件，NapCat/LLOneBot 原生卡片展示 |
| 语音降级 | 卡片失败自动降级语音（OneBot Record / AstrBot Record） |
| 图文兜底 | 语音也失败时输出封面图 + 歌名歌手 + 播放链接 |
| LLM 调用 | `@filter.llm_tool("qqmusic_search_play")`，AI 可直接搜歌点歌 |
| @机器人 | 支持 `@bot qq搜歌` 触发 |
| 并发搜索 | 10 条结果并发拉取，约 2 秒出结果 |

## 安装

1. 下载 `astrbot_plugin_qqmusic.zip`
2. AstrBot WebUI → 插件管理 → 上传插件 → 启用
3. 配置 `m_token`

## 配置

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| `m_token` | string | 是 | 慕名API令牌，[注册获取](https://xiaoapi.cn/login.html) |
| `debug` | bool | 否 | 调试日志开关 |

## m_token 获取

1. https://xiaoapi.cn/login.html 注册
2. 登录后个人中心获取 `m_token`
3. 填入插件配置面板
4. 注册送 15000 积分，每次点歌 2 积分

## 使用示例

```
/qq点歌 稻香                    → 播放第一首
/qq点歌 晴天 周杰伦             → 带歌手搜索
/qq点歌 七里香 2                → 播放第 2 首
/qq搜歌 周杰伦                  → 列表选歌

@bot qq搜歌 稻香               → @触发

LLM: "放首晴天"                → AI 自动调工具点歌
```

## 发送策略

```
oiapi 签名音乐卡片
    ↓ 签名失败 / 发送异常
语音消息（Record）
    ↓ 失败
封面图 + 歌名/歌手/音质 + 播放链接
```

## 更新日志

**v1.0.0** (2026-06-20)
- QQ 音乐无损点歌（慕名API）
- oiapi 音乐卡片签名（Json 组件发送）
- 语音 / 图文降级
- LLM Tool 支持
- 并发搜索（10 条）
- Debug 日志开关

## 反馈

点击链接加入群聊：[小云鲨交流群](https://qm.qq.com/q/uIvx32da5c)
