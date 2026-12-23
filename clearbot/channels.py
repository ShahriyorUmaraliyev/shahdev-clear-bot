"""Kanal nomidan yozilgan xabarlarni tekshirish."""
import asyncio
import logging
from typing import Dict, Optional, Tuple

from telegram.error import TelegramError
from telegram.ext import ContextTypes

from clearbot.config import config
from clearbot.database import db
from clearbot.detect import message_has_link, text_spam_reason
from clearbot.state import group_lang
from clearbot.texts import t
from clearbot.utils import _schedule_delete, safe_md, safe_send

logger = logging.getLogger(__name__)


# Guruhga bog'langan kanal keshi: {chat_id: (ts, linked_chat_id|None)}
_linked_chat: Dict[int, tuple] = {}


_LINKED_CHAT_TTL = 3600


async def _get_linked_chat_id(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> Optional[int]:
    """Guruhga bog'langan kanal ID si (muhokama guruhi uchun). Soatiga bir marta so'raladi."""
    now = asyncio.get_event_loop().time()
    cached = _linked_chat.get(chat_id)
    if cached and now - cached[0] < _LINKED_CHAT_TTL:
        return cached[1]
    try:
        info = await context.bot.get_chat(chat_id)
        linked = getattr(info, 'linked_chat_id', None)
    except TelegramError as e:
        logger.debug(f"get_chat({chat_id}) xatosi: {e}")
        # Xatoda keshni yangilamaymiz — keyingi xabarda qayta urinamiz
        return cached[1] if cached else None
    _linked_chat[chat_id] = (now, linked)
    if linked:
        logger.info(f"Guruh {chat_id} ga bog'langan kanal: {linked}")
    return linked


async def _check_sender_chat(context: ContextTypes.DEFAULT_TYPE, message) -> Optional[Tuple[bool, str]]:
    """Xabar KANAL yoki GURUH nomidan yuborilganmi va unga ruxsat bormi.

    Telegram'da bunday xabarlarda `from_user` haqiqiy odam emas — xizmat akkaunti
    (GroupAnonymousBot yoki Channel_Bot). Shuning uchun oddiy admin tekshiruvi
    ishlamaydi: get_chat_member o'sha soxta ID ni "a'zo emas" deb qaytaradi va
    guruh egasining o'z posti ham reklama deb o'chirib yuborilardi.

    None -> sender_chat yo'q, oddiy tekshiruv davom etsin
    (True, sabab)  -> ruxsat berildi
    (False, sabab) -> begona kanal
    """
    sender_chat = getattr(message, 'sender_chat', None)
    if sender_chat is None:
        return None

    chat = message.chat

    # 1. Guruhning O'ZI nomidan — ya'ni anonim admin ("Remain anonymous")
    if sender_chat.id == chat.id:
        return (True, "anonim_admin")

    # 2. Bog'langan kanalning posti avtomatik forward bo'lgan (muhokama guruhi)
    if getattr(message, 'is_automatic_forward', False):
        return (True, "boglangan_kanal_posti")

    # 3. ALLOWED_CHANNELS ro'yxatidagi kanal
    if config.is_allowed_channel(sender_chat):
        return (True, "ruxsat_berilgan_kanal")

    # 4. Guruhga bog'langan kanal nomidan yozilgan
    linked_id = await _get_linked_chat_id(context, chat.id)
    if linked_id and sender_chat.id == linked_id:
        return (True, "boglangan_kanal")

    return (False, "begona_kanal")


async def _handle_foreign_channel_message(context: ContextTypes.DEFAULT_TYPE, message) -> bool:
    """Begona kanal nomidan yozilgan xabar. O'chirilgan bo'lsa True qaytaradi.

    Kanalga odam kabi ogohlantirish berib bo'lmaydi, lekin Telegram
    ban_chat_sender_chat ni beradi — shuning uchun takroriy reklamadan keyin
    kanalning o'zi guruhdan bloklanadi. Ilgari xabar faqat o'chirilardi va
    kanali bor spammer cheksiz yozaverardi.
    """
    chat = message.chat
    sender_chat = message.sender_chat
    text = message.text or message.caption or ""

    has_link, link_reason = message_has_link(message)
    if not has_link:
        reason = text_spam_reason(message)
        if reason is None:
            return False
        logger.warning(f"🚫 KANAL MATNLI SPAM: sender_chat={sender_chat.id} chat={chat.id} ({reason})")
        try:
            await message.delete()
        except TelegramError as e:
            logger.warning(f"Kanal xabarini o'chirib bo'lmadi: {e}")
            return False
        await db.log_activity(sender_chat.id, sender_chat.username, sender_chat.title,
                              chat.id, chat.title or "Unknown", text, "spam_text", f"deleted:{reason}")
        return True

    logger.warning(
        f"🚫 KANAL REKLAMASI: sender_chat={sender_chat.id} "
        f"(@{sender_chat.username or '—'}) chat={chat.id} sabab={link_reason}"
    )

    try:
        await message.delete()
    except TelegramError as e:
        logger.warning(f"Kanal xabarini o'chirib bo'lmadi: {e}")
        return False

    await db.increment_stat('blocked_links')
    warn_count = await db.add_warning(chat.id, sender_chat.id,
                                      sender_chat.username, sender_chat.title)
    await db.log_activity(sender_chat.id, sender_chat.username, sender_chat.title,
                          chat.id, chat.title or "Unknown", text, "spam_link",
                          f"blocked_channel_warn_{warn_count}")

    lang = await group_lang(chat.id)
    extra = ""
    if 0 < warn_count and warn_count >= config.MAX_WARNS:
        try:
            await context.bot.ban_chat_sender_chat(chat.id, sender_chat.id)
            extra = t(lang, 'channel_banned')
            logger.info(f"⛔️ Kanal {sender_chat.id} guruh {chat.id} dan bloklandi")
        except TelegramError as e:
            logger.error(f"Kanalni bloklab bo'lmadi: {e}")

    name = safe_md(sender_chat.title or sender_chat.username or "Kanal")
    warning_msg = await safe_send(
        context.bot, chat.id,
        t(lang, 'channel_spam', name=name) + extra)
    if warning_msg is not None:
        _schedule_delete(context, warning_msg.chat_id, warning_msg.message_id,
                         config.WARNING_DELETE_DELAY)
    return True
