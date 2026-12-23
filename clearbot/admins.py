"""Kim admin ekanini aniqlash va adminlar keshi."""
import asyncio
import logging
from functools import wraps
from typing import Optional, Tuple

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop, ContextTypes

from clearbot.config import config

logger = logging.getLogger(__name__)


def is_bot_admin(user_id: Optional[int]) -> bool:
    """Bot egasi yoki ADMIN_IDS ro'yxatidagi qo'shimcha adminmi."""
    return bool(user_id) and user_id in config.ADMIN_IDS


def admin_only(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id if update.effective_user else None
        if not is_bot_admin(user_id):
            if update.callback_query:
                await update.callback_query.answer("❌ Sizda ruxsat yo'q!", show_alert=True)
            return
        return await func(update, context, *args, **kwargs)
    return wrapper


def error_handler(func):
    @wraps(func)
    async def wrapper(*args, **kwargs):
        try:
            return await func(*args, **kwargs)
        except ApplicationHandlerStop:
            # Bu xato emas — "boshqa handlerlar ishlamasin" degan signal
            raise
        except TelegramError as e:
            logger.error(f"Telegram error in {func.__name__}: {e}")
            raise
        except Exception as e:
            logger.exception(f"Unexpected error in {func.__name__}: {e}")
            raise
    return wrapper


# Telegram xizmat akkauntlari (rasmiy, o'zgarmas ID lar)
GROUP_ANONYMOUS_BOT_ID = 1087968824   # anonim admin nomidan yuborilgan xabarlar


CHANNEL_BOT_ID = 136817688            # kanal nomidan yuborilgan xabarlar


class AdminManager:
    """Enterprise-level admin management without global bottlenecks"""

    def __init__(self):
        self._admins = {}
        self._last_refresh = {}
        self._refreshing = {}  # To prevent duplicate API calls for the same chat
        self._refresh_interval = 600
        self._bot_id = None
        self._lock = asyncio.Lock()
        logger.info("✅ AdminManager initialized")

    async def refresh_admins(self, bot, chat_id: int) -> bool:
        if self._refreshing.get(chat_id):
            return False
            
        self._refreshing[chat_id] = True
        try:
            # Network call without global lock!
            admins = await bot.get_chat_administrators(chat_id)
            admin_ids = {admin.user.id for admin in admins}
            admin_ids |= set(config.ADMIN_IDS)

            self._admins[chat_id] = admin_ids
            self._last_refresh[chat_id] = asyncio.get_event_loop().time()

            logger.info(f"🔄 Admin list refreshed for chat {chat_id}: {len(admin_ids)} admins")
            return True
        except Exception as e:
            logger.error(f"Failed to refresh admins for chat {chat_id}: {e}")
            return False
        finally:
            self._refreshing[chat_id] = False

    def is_fresh(self, chat_id: int) -> bool:
        """Kesh hali eskirmaganmi (keraksiz API chaqiruvlarini oldini oladi)."""
        last = self._last_refresh.get(chat_id, 0)
        return bool(self._admins.get(chat_id)) and (asyncio.get_event_loop().time() - last) < self._refresh_interval

    def prune(self, active_chat_ids) -> None:
        """Faol bo'lmagan guruhlar keshini tozalaydi (memory leak oldini olish)."""
        active = set(active_chat_ids)
        for cache in (self._admins, self._last_refresh, self._refreshing):
            for cid in list(cache.keys()):
                if cid not in active:
                    del cache[cid]

    def get_stats(self):
        return {
            'cached_chats': len(self._admins),
            'total_admins': sum(len(admins) for admins in self._admins.values())
        }


admin_manager = AdminManager()


async def get_bot_id(context: ContextTypes.DEFAULT_TYPE) -> Optional[int]:
    """Bot ID keshdan olinadi.

    Ilgari har yangi a'zo qo'shilganda get_me() chaqirilardi — bu keraksiz
    Telegram so'rovi, chunki ID bir marta aniqlansa o'zgarmaydi.
    """
    if admin_manager._bot_id is None:
        try:
            admin_manager._bot_id = (await context.bot.get_me()).id
        except TelegramError as e:
            logger.error(f"Bot ID aniqlanmadi: {e}")
            return None
    return admin_manager._bot_id


async def is_definitely_admin(context: ContextTypes.DEFAULT_TYPE,
                              chat_id: int,
                              user_id: int,
                              user) -> Tuple[bool, str]:
    """Universal admin verification - PRODUCTION READY"""

    # LAYER 0: Anonymous Admin Messages (Telegram official).
    # Username ba'zan bo'sh kelishi mumkin — shuning uchun ID bo'yicha ham tekshiramiz.
    if user.is_bot and (user.username == "GroupAnonymousBot" or user.id == GROUP_ANONYMOUS_BOT_ID):
        logger.info("✅ LAYER 0: Anonymous admin message detected")
        return (True, "anonymous_admin")

    # LAYER 1: Bot owner
    if is_bot_admin(user_id):
        logger.info(f"🔥 LAYER 1: Bot owner {user_id}")
        return (True, "bot_owner")

    # LAYER 2: Cache
    try:
        if chat_id not in admin_manager._admins or not admin_manager._admins[chat_id]:
            logger.warning(f"⚠️ Admin cache empty for {chat_id}, refreshing...")
            await admin_manager.refresh_admins(context.bot, chat_id)

        if user_id in admin_manager._admins.get(chat_id, set()):
            logger.info(f"✅ LAYER 2: User {user_id} found in cache")
            return (True, "cache")

    except Exception as cache_error:
        logger.error(f"❌ LAYER 2 FAILED: {cache_error}")

    # LAYER 3: API
    try:
        logger.info(f"🔄 LAYER 3: API fallback for user {user_id}")
        member = await context.bot.get_chat_member(chat_id, user_id)

        if member.status in ['creator', 'administrator']:
            logger.info(f"✅ LAYER 3: User {user_id} verified as {member.status}")

            try:
                async with admin_manager._lock:
                    if chat_id not in admin_manager._admins:
                        admin_manager._admins[chat_id] = set()
                    admin_manager._admins[chat_id].add(user_id)
                    # DIQQAT: _last_refresh YANGILANMAYDI. Ilgari yangilanardi va
                    # kesh "to'liq va yangi" deb hisoblanib, haqiqiy to'liq yangilanish
                    # 10 daqiqa kechikardi (ro'yxatda esa faqat bitta odam bo'lardi).
            except Exception as cache_write_error:
                logger.warning(f"Admin keshiga yozib bo'lmadi: {cache_write_error}")

            return (True, "api_fallback")
        else:
            logger.info(f"👤 LAYER 3: User {user_id} is NOT admin")
            return (False, "verified_non_admin")

    except Exception as api_error:
        logger.error(f"❌ LAYER 3 FAILED: {api_error}")
        return (False, "verification_failed")
