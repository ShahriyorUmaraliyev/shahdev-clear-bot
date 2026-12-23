"""Guruh adminlari buyruqlari: /unwarn, /unban, /unmute."""
import logging
from typing import Optional, Tuple

from telegram import ChatPermissions, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from clearbot.admins import error_handler, is_definitely_admin
from clearbot.config import _INT_RE
from clearbot.database import db
from clearbot.state import group_lang
from clearbot.texts import t
from clearbot.utils import get_user_mention, safe_md, safe_reply

logger = logging.getLogger(__name__)


async def _resolve_target(update: Update, context: ContextTypes.DEFAULT_TYPE) -> Tuple[Optional[int], Optional[str]]:
    """Moderatsiya komandasi nishonini aniqlaydi: reply qilingan user yoki argument (ID/@username)."""
    message = update.effective_message
    if message.reply_to_message and message.reply_to_message.from_user:
        u = message.reply_to_message.from_user
        return u.id, get_user_mention(u)
    if context.args:
        arg = context.args[0].lstrip('@')
        if _INT_RE.fullmatch(arg):
            return int(arg), f"`{arg}`"
        try:
            async with db.get_connection() as conn:
                # Telegram username'lari katta-kichik harfni farqlamaydi.
                # Ilgari "WHERE username = ?" edi va /unban @Ali bazadagi "ali" ni topmasdi.
                row = await (await conn.execute(
                    'SELECT user_id FROM users WHERE username = ? COLLATE NOCASE', (arg,))).fetchone()
                if row:
                    return row['user_id'], f"@{safe_md(arg)}"
        except Exception as e:
            logger.error(f"_resolve_target username qidirish xatosi: {e}")
    return None, None


async def _moderation_guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Komanda guruhda va admin tomonidan chaqirilganini tekshiradi."""
    message = update.effective_message
    if not message or message.chat.type == 'private' or not message.from_user:
        return False
    is_admin, _ = await is_definitely_admin(context, message.chat.id, message.from_user.id, message.from_user)
    if not is_admin:
        await safe_reply(message, t(await group_lang(message.chat.id), 'admins_only'))
        return False
    return True


@error_handler
async def unwarn_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _moderation_guard(update, context):
        return
    message = update.effective_message
    target_id, mention = await _resolve_target(update, context)
    if not target_id:
        await safe_reply(message, t(await group_lang(message.chat.id), 'usage', command='unwarn'))
        return
    # Faqat SHU guruhdagi ogohlantirishlar tozalanadi
    await db.reset_warnings(target_id, chat_id=message.chat.id)
    await safe_reply(message, t(await group_lang(message.chat.id), 'unwarned', user=mention))


@error_handler
async def unban_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _moderation_guard(update, context):
        return
    message = update.effective_message
    target_id, mention = await _resolve_target(update, context)
    if not target_id:
        await safe_reply(message, t(await group_lang(message.chat.id), 'usage', command='unban'))
        return
    chat = message.chat
    # Ilgari xato bo'lsa ham "✅ bani olib tashlandi" deb yozilardi.
    try:
        await context.bot.unban_chat_member(chat.id, target_id, only_if_banned=True)
    except TelegramError as e:
        logger.error(f"unban failed: {e}")
        await safe_reply(message, t(await group_lang(message.chat.id), 'unban_failed', user=mention, error=safe_md(str(e)[:120])))
        return
    await db.unban_user(target_id)
    await db.reset_warnings(target_id, chat_id=chat.id)
    await safe_reply(message, t(await group_lang(message.chat.id), 'unbanned', user=mention))


@error_handler
async def unmute_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _moderation_guard(update, context):
        return
    message = update.effective_message
    target_id, mention = await _resolve_target(update, context)
    if not target_id:
        await safe_reply(message, t(await group_lang(message.chat.id), 'usage', command='unmute'))
        return
    chat = message.chat

    # Bot API 6.5 dan keyin huquqlar alohida-alohida bo'ldi: berilmagan huquq
    # "taqiqlangan" deb olinadi. Ilgari faqat 4 tasi berilardi va odam
    # matn yozardi, lekin rasm/video/fayl yuborolmasdi — ya'ni yarim mute'da qolardi.
    permissions = None
    try:
        info = await context.bot.get_chat(chat.id)
        permissions = getattr(info, 'permissions', None)
    except TelegramError as e:
        logger.debug(f"get_chat({chat.id}) permissions olinmadi: {e}")

    if permissions is None:
        permissions = ChatPermissions(
            can_send_messages=True, can_send_audios=True, can_send_documents=True,
            can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
            can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True,
            can_add_web_page_previews=True, can_invite_users=True, can_react_to_messages=True)

    try:
        await context.bot.restrict_chat_member(chat.id, target_id, permissions)
    except TelegramError as e:
        logger.error(f"unmute failed: {e}")
        await safe_reply(message, t(await group_lang(message.chat.id), 'unmute_failed'))
        return
    await db.reset_warnings(target_id, chat_id=chat.id)
    await safe_reply(message, t(await group_lang(message.chat.id), 'unmuted', user=mention))
