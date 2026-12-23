"""/start, yordam va til tanlash."""
import asyncio
import logging
from typing import Tuple

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes

from clearbot.admins import error_handler, is_bot_admin
from clearbot.config import config
from clearbot.database import db
from clearbot.handlers.commands import _moderation_guard
from clearbot.state import (
    _group_lang,
    _group_start_reply,
    _GROUP_START_REPLY_INTERVAL,
    group_lang,
    user_lang,
)
from clearbot.texts import LANGUAGES, t
from clearbot.utils import (
    _schedule_delete,
    format_uz_time,
    plain_text,
    safe_md,
    safe_reply,
    safe_send,
)

logger = logging.getLogger(__name__)


def _welcome(user) -> Tuple[str, InlineKeyboardMarkup]:
    """Shaxsiy chatdagi bosh sahifa: matn va tugmalar."""
    lang = user_lang(user)
    keyboard = [
        [InlineKeyboardButton(t(lang, 'btn_add'), url=f"https://t.me/{config.BOT_USERNAME}?startgroup=true")],
        [InlineKeyboardButton(t(lang, 'btn_help'), callback_data="help")]
    ]
    if is_bot_admin(user.id):
        keyboard.append([InlineKeyboardButton("📊 Admin Panel", callback_data="admin")])
    return t(lang, 'welcome', name=safe_md(user.first_name)), InlineKeyboardMarkup(keyboard)


@error_handler
async def start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    message = update.message
    if not message or not message.from_user:
        return

    user = message.from_user

    if message.chat.type != 'private':
        # GURUHDA: javob 5 daqiqada eng ko'pi bir marta va o'zi o'chadi.
        # Ilgari har /start ga javob yozilardi — istalgan odam bot bilan
        # guruhni spamlay olardi (komandalar flood hisobiga ham tushmaydi).
        now = asyncio.get_event_loop().time()
        if now - _group_start_reply.get(message.chat.id, 0) < _GROUP_START_REPLY_INTERVAL:
            return
        _group_start_reply[message.chat.id] = now
        reply = await safe_reply(
            message, t(await group_lang(message.chat.id), 'group_start'))
        if reply is not None:
            _schedule_delete(context, reply.chat_id, reply.message_id, 15)
        return

    is_new_user = False
    try:
        async with db.get_connection() as conn:
            existing_user = await (await conn.execute('SELECT user_id FROM users WHERE user_id = ?', (user.id,))).fetchone()
            is_new_user = existing_user is None
    except Exception as e:
        logger.error(f"Error checking if user is new: {e}")
        is_new_user = False

    await db.update_user(user.id, user.username, user.first_name, count_message=False)
    # Shaxsiy chatda /start bosgan — broadcast yetib boradigan user deb belgilaymiz
    await db.mark_user_started(user.id, user.username, user.first_name)

    if is_new_user:
        celebration_text = t(user_lang(user), 'new_user', name=safe_md(user.first_name))
        # DIQQAT: bu yerda asyncio.sleep() YO'Q — u butun botni to'xtatib turardi.
        await safe_reply(message, celebration_text)

        username_display = f"@{safe_md(user.username)}" if user.username else safe_md(user.first_name)
        admin_notification = (
            f"🎉 **YANGI FOYDALANUVCHI!**\n\n"
            f"👤 Ism: {safe_md(user.first_name)}\n"
            f"🆔 Username: {username_display}\n"
            f"🔢 ID: `{user.id}`\n"
            f"⏰ {format_uz_time()}\n\n"
            f"🎊 Bot foydalanuvchilari yana 1 taga ko'paydi!"
        )
        if await safe_send(context.bot, config.ADMIN_ID, admin_notification) is not None:
            logger.info(f"✅ New user notification: {user.id}")

    welcome_text, markup = _welcome(user)

    try:
        await message.reply_text(welcome_text, reply_markup=markup, parse_mode='Markdown')
    except BadRequest:
        await message.reply_text(plain_text(welcome_text), reply_markup=markup)


@error_handler
async def help_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query

    if query:
        await query.answer()
        help_text = t(user_lang(update.effective_user), 'help')
        keyboard = [
            [InlineKeyboardButton(f"💬 {config.OWNER_NAME}", url=f"tg://user?id={config.ADMIN_ID}")],
            [InlineKeyboardButton(t(user_lang(update.effective_user), 'btn_back'), callback_data="back")]
        ]

        try:
            await query.edit_message_text(help_text, reply_markup=InlineKeyboardMarkup(keyboard))
        except TelegramError as e:
            logger.error(f"Error in help_handler: {e}")
    else:
        if update.message:
            help_text = t(user_lang(update.effective_user), 'help')
            keyboard = [[InlineKeyboardButton(f"💬 {config.OWNER_NAME}", url=f"tg://user?id={config.ADMIN_ID}")]]
            await update.message.reply_text(help_text, reply_markup=InlineKeyboardMarkup(keyboard))


@error_handler
async def back_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    context.user_data['broadcast_mode'] = None

    user = query.from_user
    welcome_text, markup = _welcome(user)

    try:
        await query.edit_message_text(welcome_text, reply_markup=markup, parse_mode='Markdown')
    except TelegramError as e:
        logger.error(f"Error in back_handler: {e}")


@error_handler
async def lang_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/lang uz|ru|en — guruh tilini o'zgartiradi (faqat guruh adminlari)."""
    if not await _moderation_guard(update, context):
        return
    message = update.effective_message
    chat = message.chat
    lang = context.args[0].lower() if context.args else ''
    if lang not in LANGUAGES:
        current = await group_lang(chat.id)
        await safe_reply(message, t(current, 'lang_usage', current=LANGUAGES[current]))
        return
    if not await db.set_group_lang(chat.id, chat.title or "Unknown", lang):
        await safe_reply(message, t(await group_lang(chat.id), 'lang_failed'))
        return
    _group_lang[chat.id] = lang
    await safe_reply(message, t(lang, 'lang_set', current=LANGUAGES[lang]))
