"""Botga shaxsiy chatda yozilgan xabarlar."""
import asyncio
import logging

from telegram import Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from clearbot.admins import error_handler, is_bot_admin
from clearbot.config import config
from clearbot.database import db
from clearbot.flood import pm_flood_control
from clearbot.handlers.broadcast import run_broadcast_task
from clearbot.state import (
    _pm_daily,
    _PM_FLOOD_WARN_INTERVAL,
    _pm_flood_warn_ts,
    _PM_NOTIFY_INTERVAL,
    _pm_notify_ts,
    user_lang,
)
from clearbot.texts import t
from clearbot.utils import format_uz_time, get_uz_time, safe_reply

logger = logging.getLogger(__name__)


@error_handler
async def private_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return

    user = update.message.from_user
    message = update.message

    # FLOOD HIMOYASI (shaxsiy chat). Ilgari bu yerda hech qanday limit yo'q edi:
    # istalgan odam adminning shaxsiy chatini minglab xabar bilan to'ldirib,
    # botni Telegram rate-limitiga uchratishi mumkin edi (bu paytda guruhlarda ham ishlamaydi).
    if not is_bot_admin(user.id) and await pm_flood_control.check(user.id):
        now = asyncio.get_event_loop().time()
        if now - _pm_flood_warn_ts.get(user.id, 0) > _PM_FLOOD_WARN_INTERVAL:
            _pm_flood_warn_ts[user.id] = now
            try:
                await message.reply_text(t(user_lang(user), 'pm_flood'))
            except TelegramError:
                pass
        logger.warning(f"🚫 PM FLOOD: user {user.id} xabari adminga yuborilmadi")
        return

    await db.update_user(user.id, user.username, user.first_name, count_message=False)
    # Shaxsiy chatga yozgan — botni ochgan, broadcast yetib boradigan user
    await db.mark_user_started(user.id, user.username, user.first_name)

    if not is_bot_admin(user.id):
        # KUNLIK CHEK: bir odam adminning chatini kun bo'yi to'ldirib tashlamasin
        today = get_uz_time().strftime('%Y-%m-%d')
        day, count = _pm_daily.get(user.id, (today, 0))
        if day != today:
            count = 0
        if count >= config.PM_DAILY_LIMIT:
            _pm_daily[user.id] = (today, count + 1)
            if count == config.PM_DAILY_LIMIT:
                await safe_reply(message, t(user_lang(user), 'pm_limit'))
            logger.warning(f"🚫 PM KUNLIK CHEK: user {user.id} xabari yuborilmadi")
            return
        _pm_daily[user.id] = (today, count + 1)

        try:
            # Info-header (kim yozayotgani) faqat 5 daqiqada bir marta — admin chati spamlanmaydi.
            # Xabarning o'zi har doim forward qilinadi.
            now = asyncio.get_event_loop().time()
            if now - _pm_notify_ts.get(user.id, 0) > _PM_NOTIFY_INTERVAL:
                _pm_notify_ts[user.id] = now
                username = user.username or user.first_name or "Unknown"
                user_info = f"📨 YANGI XABAR\n\n👤 User: {username}\n🆔 ID: {user.id}\n⏰ {format_uz_time()}"
                await context.bot.send_message(chat_id=config.ADMIN_ID, text=user_info)

            await message.forward(config.ADMIN_ID)
            logger.info(f"Message from user {user.id} forwarded to admin")
        except TelegramError as e:
            logger.error(f"Error forwarding message to admin: {e}")

        return

    broadcast_mode = context.user_data.get('broadcast_mode')

    if not broadcast_mode:
        return

    # Bir vaqtning o'zida ikkita broadcast ketishini oldini olamiz
    if context.user_data.get('broadcast_running'):
        await update.message.reply_text("⏳ Avvalgi xabar yuborilmoqda, tugashini kuting.", parse_mode='Markdown')
        return

    context.user_data['broadcast_mode'] = None
    context.user_data['broadcast_running'] = True
    context.user_data['broadcast_cancel'] = False
    context.application.create_task(
        run_broadcast_task(context.bot, update.message.chat_id, update.message.message_id,
                           broadcast_mode, context.user_data))
