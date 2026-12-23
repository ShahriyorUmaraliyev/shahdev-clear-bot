"""Xotiradagi keshlar: guruh tili, guruh ma'lumoti, shaxsiy chat."""
import asyncio
import logging
from typing import Dict, Optional, Tuple

from telegram.error import TelegramError
from telegram.ext import ContextTypes

from clearbot.config import config
from clearbot.database import db
from clearbot.texts import LANGUAGES, pick_language
from clearbot.utils import get_uz_time

logger = logging.getLogger(__name__)


# Guruh ma'lumotini yangilash keshi: {chat_id: (last_fetch_ts, oxirgi_yozilgan_nom)}
_group_refresh: Dict[int, Tuple[float, Optional[str]]] = {}


_GROUP_REFRESH_INTERVAL = 3600  # 1 soat


# Guruh tili keshi: {chat_id: 'uz' | 'ru' | 'en'}
_group_lang: Dict[int, str] = {}


async def group_lang(chat_id: int) -> str:
    if chat_id not in _group_lang:
        try:
            saved = await db.get_group_lang(chat_id)
        except Exception as e:
            # Keshlamaymiz — keyingi xabarda qayta uriniladi
            logger.warning(f"Guruh tili o'qilmadi ({chat_id}): {e}")
            return config.DEFAULT_LANG
        _group_lang[chat_id] = saved if saved in LANGUAGES else config.DEFAULT_LANG
    return _group_lang[chat_id]


def user_lang(user) -> str:
    """Shaxsiy chat tili — foydalanuvchining Telegram tili bo'yicha."""
    return pick_language(getattr(user, 'language_code', None), config.DEFAULT_LANG)


# Adminga "yangi xabar" bildirishnomasi throttle keshi: {user_id: last_notify_ts}
_pm_notify_ts: Dict[int, float] = {}


_PM_NOTIFY_INTERVAL = 300  # har userdan info-header eng ko'pi 5 daqiqada bir marta


# Shaxsiy chatda flood ogohlantirishi throttle keshi: {user_id: last_warn_ts}
_pm_flood_warn_ts: Dict[int, float] = {}


_PM_FLOOD_WARN_INTERVAL = 60


# Kunlik chek: {user_id: (sana, soni}. Burst limiti 10 sekundda 5 ta edi —
# ya'ni bitta odam kuniga 40 mingdan ortiq xabarni adminning chatiga
# yo'naltirishi mumkin edi. Endi kunlik chek ham bor.
_pm_daily: Dict[int, Tuple[str, int]] = {}


# Kesh yoshi: eski yozuvlar tozalanadi (xotira oqishini oldini olish)
_PM_CACHE_TTL = 86400


def _prune_pm_caches() -> None:
    """_pm_notify_ts va _pm_flood_warn_ts keshlarini tozalaydi.

    Ilgari _pm_notify_ts HECH QACHON tozalanmasdi — botga yozgan har bir odam
    xotirada abadiy qolardi (sekin xotira oqishi).
    """
    now = asyncio.get_event_loop().time()
    removed = 0
    for cache in (_pm_notify_ts, _pm_flood_warn_ts):
        for uid, ts in list(cache.items()):
            if now - ts > _PM_CACHE_TTL:
                del cache[uid]
                removed += 1

    # Kunlik hisob: bugungi bo'lmagan yozuvlar keraksiz
    today = get_uz_time().strftime('%Y-%m-%d')
    for uid, (day, _cnt) in list(_pm_daily.items()):
        if day != today:
            del _pm_daily[uid]
            removed += 1
    if removed:
        logger.debug(f"PM keshidan {removed} ta eski yozuv tozalandi")


async def _maybe_update_group(context: ContextTypes.DEFAULT_TYPE, chat) -> None:
    """Guruhni DB ga yozadi — lekin HAR XABARDA emas.

    Ilgari member_count uchun API chaqiruvi throttle qilingan, bazaga yozish esa
    har bir xabarda bajarilardi (sekundiga yuzlab keraksiz yozuv). Endi yozuv
    faqat nom o'zgarganda yoki throttle muddati tugaganda bajariladi.
    """
    now = asyncio.get_event_loop().time()
    last, known_title = _group_refresh.get(chat.id, (0.0, None))
    title = chat.title or "Unknown"

    if now - last > _GROUP_REFRESH_INTERVAL:
        try:
            member_count = await context.bot.get_chat_member_count(chat.id)
            await db.update_group(chat.id, title, member_count)
            _group_refresh[chat.id] = (now, title)
            return
        except TelegramError as e:
            # Xato bo'lsa bir soat kutmaymiz — 5 daqiqadan keyin qayta urinamiz
            _group_refresh[chat.id] = (now - _GROUP_REFRESH_INTERVAL + 300, known_title)
            logger.debug(f"get_chat_member_count({chat.id}) xatosi: {e}")

    if known_title != title:
        # Nom o'zgardi — faqat shu holatda yozamiz (API chaqiruvisiz)
        await db.update_group(chat.id, title)
        _group_refresh[chat.id] = (_group_refresh.get(chat.id, (now, None))[0], title)


# Guruhda /start ga javob berish throttle'i: {chat_id: last_reply_ts}
_group_start_reply: Dict[int, float] = {}


_GROUP_START_REPLY_INTERVAL = 300
