"""
QQ点歌插件 - 慕名API QQ音乐无损音频点歌
API文档: https://xiaoapi.cn/?id=yy_sq
接口地址: https://api.suol.cc/v1/yy_sq.php

配置: WebUI 仅需填写 m_token
发送: 音乐卡片(oiapi签名) → 语音 → 图文（自动降级）
"""

import asyncio
import json
import traceback
from typing import Optional

import aiohttp

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
from astrbot.api import AstrBotConfig
from astrbot.api.message_components import Record, Image, Plain, Json
from astrbot.core.utils.session_waiter import SessionController, session_waiter

# ── 常量 ──────────────────────────────────────────
API_URL        = "https://api.suol.cc/v1/yy_sq.php"
SIGN_URL       = "https://oiapi.net/api/QQMusicJSONArk/"
SEARCH_LIMIT   = 10
SELECT_TIMEOUT = 60
HTTP_TIMEOUT   = 8


@register("astrbot_plugin_qqmusic", "xiaoyunsha", "QQ音乐点歌插件，语音/图文发送", "1.0.0")
class QQMusicPlugin(Star):

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self._config = config
        self.session: Optional[aiohttp.ClientSession] = None
        self._warned_no_token = False

    # ── 生命周期 ──────────────────────────────────

    async def initialize(self):
        self.session = aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT)
        )
        logger.info("[QQ点歌] 已加载")

    async def terminate(self):
        if self.session:
            await self.session.close()
        logger.info("[QQ点歌] 已卸载")

    # ── 配置 ──────────────────────────────────────

    @property
    def token(self) -> str:
        return (self._config or {}).get("m_token", "")

    @property
    def _debug(self) -> bool:
        return bool((self._config or {}).get("debug", False))

    def _log(self, msg: str):
        """调试日志：仅 debug=true 时输出"""
        if self._debug:
            logger.info(f"[QQ点歌·debug] {msg}")

    # ── API ───────────────────────────────────────

    async def _api_call(self, keyword: str, n: Optional[int] = None) -> Optional[dict]:
        if not self.token:
            return None
        params = {"type": "qq", "msg": keyword, "m_token": self.token}
        if n is not None:
            params["n"] = n
        try:
            async with self.session.get(API_URL, params=params) as resp:
                if resp.status != 200:
                    return None
                data = json.loads(await resp.text())
        except asyncio.TimeoutError:
            return None
        except Exception:
            return None
        code = data.get("code")
        try:
            code = int(code)
        except (TypeError, ValueError):
            pass
        if code != 200:
            self._log(f"API code={code}")
            return None
        return data

    async def _fetch_song(self, keyword: str, index: int = 1) -> Optional[dict]:
        return await self._api_call(keyword, n=index)

    async def _fetch_songs(self, keyword: str) -> list:
        """并发搜索"""
        tasks = [self._api_call(keyword, n=i) for i in range(1, SEARCH_LIMIT + 1)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        songs = []
        for r in results:
            if isinstance(r, dict) and r.get("code") in (200, "200"):
                songs.append(r)
            elif isinstance(r, dict) and not songs:
                break
        return songs

    # ── 发送（card → voice → text）─────────────────

    async def _send_card(self, event: AstrMessageEvent, song: dict) -> bool:
        """oiapi.net 签名 → AstrBot Json 组件 → 音乐卡片"""
        url    = song.get("url", "")
        name   = song.get("name", "未知")
        singer = song.get("singer", "未知")
        cover  = song.get("cover", "")

        if not url:
            return False

        # 调签名 API
        try:
            params = {
                "url": url, "format": "qq",
                "song": name, "singer": singer,
                "cover": cover, "jump": url,
            }
            async with self.session.get(SIGN_URL, params=params) as resp:
                if resp.status != 200:
                    return False
                sign_data = await resp.json()
        except Exception as e:
            self._log(f"签名API失败: {e}")
            return False

        # 取卡片数据: code=1 成功, data 里是 ark JSON
        if sign_data.get("code") != 1 or not sign_data.get("data"):
            self._log(f"签名失败: code={sign_data.get('code')}")
            return False

        ark_data = sign_data["data"]
        token = ark_data.get("config", {}).get("token", "")

        # AstrBot Json 组件发送
        try:
            json_card = Json(data=ark_data, config={"token": token})
            await event.send(event.chain_result([json_card]))
            logger.info(f"[QQ点歌] 卡片: {name}")
            return True
        except Exception as e:
            self._log(f"卡片发送异常: {e}")
        return False

    async def _send_voice(self, event: AstrMessageEvent, song: dict) -> bool:
        """语音: OneBot(通过event.bot) → AstrBot Record组件 → 降级"""
        url = song.get("url", "")
        if not url:
            return False

        # 方式1: event.bot 发 OneBot 语音
        bot = getattr(event, "bot", None)
        if bot and hasattr(bot, "api"):
            message = [{"type": "record", "data": {"file": url}}]
            try:
                if event.is_private_chat():
                    await bot.api.call_action("send_private_msg",
                        user_id=event.get_sender_id(),
                        message=message)
                else:
                    await bot.api.call_action("send_group_msg",
                        group_id=event.get_group_id(),
                        message=message)
                return True
            except Exception as e:
                self._log(f"语音 OneBot 失败: {e}")

        # 方式2: AstrBot Record 组件
        try:
            await event.send(event.chain_result([Record.fromURL(url)]))
            return True
        except Exception as e:
            self._log(f"语音 Record 失败: {e}")


    async def _send_text(self, event: AstrMessageEvent, song: dict) -> None:
        """图文兜底"""
        name    = song.get("name", "未知")
        singer  = song.get("singer", "未知")
        quality = song.get("quality", "未知")
        cover   = song.get("cover", "")
        url     = song.get("url", "")

        if cover:
            try:
                chain = [
                    Plain(f"🎵 {name} - {singer}  [{quality}]\n"),
                    Image.fromURL(cover),
                    Plain(f"\n🔗 {url}"),
                ]
                await event.send(event.chain_result(chain))
                logger.info(f"[QQ点歌] 图文: {name}")
                return
            except Exception as e:
                self._log(f"封面图发送失败: {e}")

        await event.send(
            event.plain_result(
                f"🎵 {name} - {singer}\n音质: {quality}\n🔗 {url}"
            )
        )

    async def _send(self, event: AstrMessageEvent, song: dict) -> None:
        """卡片 → 语音 → 图文（自动降级）"""
        name = song.get("name", "?")

        if await self._send_card(event, song):
            return
        if await self._send_voice(event, song):
            logger.info(f"[QQ点歌] 语音: {name}")
            return
        self._log(f"降级图文: {name}")
        await self._send_text(event, song)

    # ── /qq点歌 ────────────────────────────────────

    @filter.command("qq点歌")
    async def cmd_play(self, event: AstrMessageEvent, keyword: str = ""):
        """qq点歌 <歌名 歌手> [序号]"""
        # AstrBot 可能按空格截断 keyword，用 message_str 补全
        full = event.message_str.strip()
        for prefix in ("/qq点歌 ", "qq点歌 ", "QQ点歌 "):
            if full.startswith(prefix):
                keyword = full[len(prefix):].strip()
                break
        if not keyword:
            yield event.plain_result("用法: /qq点歌 <歌名> [序号]\n例: /qq点歌 稻香")
            return

        parts = keyword.strip().split()
        index = 1
        if parts[-1].isdigit():
            index = int(parts[-1])
            keyword = " ".join(parts[:-1])

        if not keyword:
            yield event.plain_result("请输入歌名")
            return
        if not self.token:
            yield event.plain_result("⚠ 请先配置 m_token")
            return

        song = await self._fetch_song(keyword, index)
        if not song:
            yield event.plain_result(f"❌ 未找到「{keyword}」")
            return

        await self._send(event, song)

    # ── /qq搜歌 ────────────────────────────────────

    @filter.command("qq搜歌")
    async def cmd_search(self, event: AstrMessageEvent, keyword: str = ""):
        """qq搜歌 <歌名> — 并发搜索列表"""
        full = event.message_str.strip()
        for prefix in ("/qq搜歌 ", "qq搜歌 ", "QQ搜歌 "):
            if full.startswith(prefix):
                keyword = full[len(prefix):].strip()
                break
        if not keyword:
            yield event.plain_result("用法: /qq搜歌 <歌名>\n例: /qq搜歌 周杰伦")
            return
        if not self.token:
            yield event.plain_result("⚠ 请先配置 m_token")
            return

        keyword = keyword.strip()
        yield event.plain_result(f"🔍 搜索「{keyword}」…")

        songs = await self._fetch_songs(keyword)
        if not songs:
            yield event.plain_result(f"❌ 未找到「{keyword}」")
            return

        lines = [f"🔍 「{keyword}」:\n"]
        for i, s in enumerate(songs, 1):
            lines.append(
                f"  {i}. {s.get('name','?')} - {s.get('singer','?')} [{s.get('quality','?')}]"
            )
        lines.append(f"\n⏳ {SELECT_TIMEOUT}s 内发序号，q 取消")
        yield event.plain_result("\n".join(lines))

        @session_waiter(timeout=SELECT_TIMEOUT)
        async def waiter(controller: SessionController, evt: AstrMessageEvent):
            raw = evt.message_str.strip()

            if raw.lower() == "q":
                await evt.send(evt.plain_result("已取消"))
                controller.stop()
                return

            # 提取序号: 纯数字 "1" 或 "qq点歌 1" 都支持
            idx = None
            try:
                idx = int(raw)
            except ValueError:
                for prefix in ("qq点歌 ", "QQ点歌 ", "/qq点歌 ", "点歌 "):
                    if raw.startswith(prefix):
                        try:
                            idx = int(raw[len(prefix):].strip())
                        except ValueError:
                            pass
                        break
                if idx is None:
                    self._log(f"搜歌忽略: {raw}")
                    return

            if 1 <= idx <= len(songs):
                self._log(f"搜歌选中: idx={idx} {songs[idx-1].get('name')}")
                try:
                    await self._send(evt, songs[idx - 1])
                except Exception as e:
                    self._log(f"搜歌发送异常: {e}")
                    await evt.send(evt.plain_result(f"❌ 发送失败: {e}"))
                controller.stop()
            else:
                await evt.send(evt.plain_result(f"范围 1~{len(songs)}"))

        try:
            await waiter(event)
        except TimeoutError:
            yield event.plain_result("⏰ 超时")

    # ── LLM 工具 ───────────────────────────────────

    @filter.llm_tool("qqmusic_search_play")
    async def llm_qqmusic(
        self, event: AstrMessageEvent, keyword: str, index: int = -1
    ) -> str:
        """搜索并播放QQ音乐歌曲。
        - 搜索: 提供 keyword（歌名或歌手），不传 index 或 index=-1，返回搜索结果JSON列表。
        - 播放: 提供 keyword 和 index（0开始），直接向用户发送音乐卡片。
        点歌成功后返回"点歌成功！"无需再回复。

        Args:
            keyword (string): 歌名或歌手
            index (number): 歌曲序号，-1仅搜索，0播第一首，以此类推
        """
        songs = await self._fetch_songs(keyword)
        if not songs:
            return "未找到相关歌曲"

        if index < 0:
            # 返回搜索结果供 LLM 展示
            items = []
            for i, s in enumerate(songs):
                items.append({
                    "index": i,
                    "name": s.get("name", "?"),
                    "singer": s.get("singer", "?"),
                    "quality": s.get("quality", "?"),
                })
            return json.dumps(items, ensure_ascii=False)

        if index >= len(songs):
            return f"序号 {index} 超出范围，最多 {len(songs)-1}"

        await self._send(event, songs[index])
        return "点歌成功！"

    # ── @机器人 ────────────────────────────────────

    @filter.event_message_type(filter.EventMessageType.ALL)
    async def on_message(self, event: AstrMessageEvent):
        """仅处理未被 @filter.command 覆盖的消息"""
        if not event.is_at_or_wake_command:
            return

        msg = event.message_str.strip()
        lower = msg.lower()

        # 以下指令均有 @filter.command 覆盖，这里不做重复处理:
        #   qq点歌 → cmd_play
        #   qq搜歌 → cmd_search

        # 如将来需要支持 @机器人 自然语言，在此追加
