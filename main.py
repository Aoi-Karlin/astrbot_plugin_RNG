import random
import re

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

# 匹配 "<max>" 或 "<max>+<n>" / "<max>-<n>"，允许中间有空格
EXPR_PATTERN = re.compile(r"^(\d+)\s*(?:([+-])\s*(\d+))?$")
# 去掉消息开头可能残留的唤醒前缀与指令名，如 "/d "、"d "
CMD_PREFIX_PATTERN = re.compile(r"^\s*[/!！]?\s*d\s*", re.IGNORECASE)

MAX_SIDES = 1_000_000_000
USAGE = "用法：/d {max}，例如 /d 20；也可加减点数，例如 /d 20+3、/d 20-2"


class RNGPlugin(Star):
    """简单骰子插件：/d {max} 掷 1~max，支持直接加点/减点。"""

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.config = config

    @filter.command("d")
    async def roll(self, event: AstrMessageEvent):
        """掷骰：/d {max}，可附加 +n / -n 修正。"""
        try:
            raw = CMD_PREFIX_PATTERN.sub("", event.message_str, count=1).strip()
            match = EXPR_PATTERN.match(raw)
            if not match:
                yield event.plain_result(USAGE)
                return

            sides = int(match.group(1))
            if not 1 <= sides <= MAX_SIDES:
                yield event.plain_result(f"max 需在 1 到 {MAX_SIDES} 之间。")
                return

            roll = random.randint(1, sides)
            sign, amount = match.group(2), match.group(3)
            if sign:
                delta = int(amount) if sign == "+" else -int(amount)
                total = roll + delta
                result = f"d{sides}{sign}{amount} = {roll}{sign}{amount} = {total}"
            else:
                result = f"d{sides} = {roll}"

            if self.config.get("use_llm", False):
                comment = await self._llm_comment(event, result)
                if comment:
                    result = f"{result}\n{comment}"

            yield event.plain_result(result)
        except Exception as e:
            logger.error(f"roll handler error: {e}")
            yield event.plain_result("掷骰时出错了，请稍后再试。")

    async def _llm_comment(self, event: AstrMessageEvent, result: str) -> str:
        """调用当前会话的 LLM 对掷骰结果做简短点评，失败时返回空字符串。"""
        try:
            umo = event.unified_msg_origin
            provider_id = await self.context.get_current_chat_provider_id(umo=umo)
            resp = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=(
                    f"用户刚刚掷了骰子，结果是：{result}。"
                    "请用一句简短、有趣的话点评这个结果，不要超过 30 个字。"
                ),
            )
            return (resp.completion_text or "").strip()
        except Exception as e:
            logger.error(f"llm comment failed: {e}")
            return ""

    async def terminate(self):
        """插件卸载/停用时调用，本插件无需清理资源。"""
        logger.info("astrbot_plugin_RNG terminated")
