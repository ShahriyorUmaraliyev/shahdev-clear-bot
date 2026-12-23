"""Flood nazorati: qisqa vaqtda juda ko'p yozganlarni aniqlaydi."""
import asyncio
import logging
from typing import Optional

from clearbot.config import config

logger = logging.getLogger(__name__)


class FloodControl:
    """Professional flood control without global locks"""

    def __init__(self, limit: int = 3, window: int = 5):
        self._data = {}
        self._limit = limit
        self._window = window

    async def check(self, user_id: int, is_bot: bool = False, is_admin: bool = False,
                    chat_id: Optional[int] = None) -> bool:
        # Faqat ADMIN ozod. Ilgari `is_bot` ham ozod edi va mantiq qarama-qarshi chiqardi:
        # begona bot flood qilsa hech narsa bo'lmasdi, lekin link yuborsa ban bo'lardi.
        if is_admin:
            return False

        # Hisoblagich HAR GURUH uchun alohida: odam 3 xil guruhda bittadan yozsa
        # bu flood emas (ilgari shunday hisoblanib, xabari o'chirilardi).
        key = (chat_id, user_id) if chat_id is not None else user_id

        now = asyncio.get_event_loop().time()

        if key not in self._data:
            self._data[key] = [now]
            return False

        self._data[key] = [t for t in self._data[key] if now - t < self._window]
        self._data[key].append(now)

        is_flooding = len(self._data[key]) > self._limit

        if is_flooding:
            logger.warning(f"🚫 FLOOD: User {user_id} sent {len(self._data[key])} messages in {self._window}s (chat {chat_id})")

        return is_flooding

    async def cleanup(self) -> int:
        now = asyncio.get_event_loop().time()
        stale_keys = [
            key for key, times in self._data.items()
            if all(now - t >= self._window for t in times)
        ]
        for key in stale_keys:
            del self._data[key]

        if stale_keys:
            logger.debug(f"Cleaned {len(stale_keys)} flood control entries")
        return len(stale_keys)

    def get_stats(self):
        return {
            'tracked_users': len(self._data),
            'total_messages': sum(len(times) for times in self._data.values())
        }


flood_control = FloodControl(config.FLOOD_LIMIT, config.FLOOD_WINDOW_SECONDS)


# Shaxsiy chat uchun alohida, yumshoqroq limit — adminning DM'i flood qilinmasligi uchun
pm_flood_control = FloodControl(config.PM_FLOOD_LIMIT, config.PM_FLOOD_WINDOW_SECONDS)
