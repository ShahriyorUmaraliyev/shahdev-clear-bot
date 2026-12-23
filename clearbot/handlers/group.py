"""Guruh xabarlarini tekshirish va yangi a'zolar."""
import logging
from datetime import timedelta

from telegram import ChatPermissions, Update
from telegram.error import TelegramError
from telegram.ext import ApplicationHandlerStop, ContextTypes

from clearbot.admins import admin_manager, error_handler, get_bot_id, is_definitely_admin
from clearbot.channels import _check_sender_chat, _handle_foreign_channel_message
from clearbot.config import config
from clearbot.database import db
from clearbot.detect import message_has_link, text_spam_reason
from clearbot.flood import flood_control
from clearbot.state import _group_lang, _maybe_update_group, group_lang, user_lang
from clearbot.texts import t
from clearbot.utils import (
    _schedule_delete,
    get_user_mention,
    get_uz_time,
    safe_md,
    safe_reply,
    safe_send,
)

logger = logging.getLogger(__name__)


async def _handle_text_spam(context: ContextTypes.DEFAULT_TYPE, message) -> None:
    """Havolasiz spamni o'chiradi. O'chirilgan bo'lsa ApplicationHandlerStop ko'taradi.

    Matndan aniqlash ba'zan xato qiladi, shuning uchun bu yerda ogohlantirish
    hisoblanmaydi va mute/ban qo'llanmaydi — xabarning o'zi o'chiriladi, xolos.
    """
    reason = text_spam_reason(message)
    if reason is None:
        return

    user, chat = message.from_user, message.chat
    logger.warning(f"🚫 TEXT SPAM: user {user.id} in chat {chat.id} ({reason})")
    try:
        await message.delete()
    except TelegramError as e:
        logger.warning(f"Matnli spamni o'chirib bo'lmadi: {e}")
        return

    await db.log_activity(user.id, user.username, user.first_name, chat.id,
                          chat.title or "Unknown", message.text or message.caption or "",
                          "spam_text", f"deleted:{reason}")
    warning_msg = await safe_send(
        context.bot, chat.id,
        t(await group_lang(chat.id), 'text_spam', user=get_user_mention(user)))
    if warning_msg is not None:
        _schedule_delete(context, warning_msg.chat_id, warning_msg.message_id,
                         config.WARNING_DELETE_DELAY)
    raise ApplicationHandlerStop


@error_handler
async def group_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Guruh xabarlarini tekshiradi (yangi VA tahrirlangan, KOMANDALAR ham).

    Bu handler -1 guruhda ro'yxatdan o'tadi — ya'ni boshqa handlerlardan OLDIN
    ishlaydi. Shuning uchun "/reklama http://spam.com" kabi xabar ham tekshiriladi.
    Xabar o'chirilsa ApplicationHandlerStop ko'tariladi va qolgan handlerlar
    (masalan /start javobi) o'chirilgan xabarga javob bermaydi.
    """
    message = update.effective_message
    if not message or not message.from_user:
        return

    user = message.from_user
    chat = message.chat
    message_text = message.text or message.caption or "[media]"

    await _maybe_update_group(context, chat)

    # KANAL/GURUH NOMIDAN yuborilgan xabarlar: oddiy admin tekshiruvi ularga ishlamaydi,
    # chunki from_user — soxta xizmat akkaunti. Shuning uchun alohida tekshiramiz.
    sender_verdict = await _check_sender_chat(context, message)
    if sender_verdict is not None:
        allowed, reason = sender_verdict
        if allowed:
            logger.info(
                f"✅ SENDER_CHAT BYPASS: chat={chat.id}, "
                f"sender_chat={message.sender_chat.id}, sabab={reason}"
            )
            return
        if await _handle_foreign_channel_message(context, message):
            raise ApplicationHandlerStop
        return

    is_admin, verification_method = await is_definitely_admin(context, chat.id, user.id, user)

    if is_admin:
        logger.info(f"✅ ADMIN BYPASS: user_id={user.id}, username={user.username}, "
                    f"is_bot={user.is_bot}, chat={chat.id}, method={verification_method}")
        await db.update_user(user.id, user.username, user.first_name, bump_total=True)
        return

    # FAIL-OPEN: admin tekshiruvi tarmoq/API xatosi tufayli AMALGA OSHMAGAN bo'lsa,
    # foydalanuvchini jazolamaymiz. Noaniqlikda admin foydasiga ishlaymiz.
    if verification_method == "verification_failed":
        logger.warning(
            f"⚠️ SKIP MODERATION: user {user.id} chat {chat.id} — admin holati aniqlanmadi "
            f"(API xatosi). Xavfsizlik uchun jazo qo'llanmadi."
        )
        await db.update_user(user.id, user.username, user.first_name, bump_total=True)
        return

    logger.info(f"👤 REGULAR USER: user_id={user.id}, username={user.username}, "
                f"is_bot={user.is_bot}, chat={chat.id}, verification={verification_method}")

    await db.update_user(user.id, user.username, user.first_name, bump_total=True)

    # ---------- FLOOD ----------
    if await flood_control.check(user.id, is_bot=user.is_bot, is_admin=is_admin, chat_id=chat.id):
        logger.warning(f"🚫 FLOOD DETECTED: user {user.id} in chat {chat.id}")
        await db.log_activity(user.id, user.username, user.first_name, chat.id,
                              chat.title or "Unknown", message_text, "flood", "blocked")
        deleted = True
        try:
            await message.delete()
        except TelegramError as e:
            deleted = False
            logger.warning(f"Flood xabarini o'chirib bo'lmadi: {e}")

        warning_msg = await safe_reply(
            message,
            t(await group_lang(chat.id), 'flood', user=get_user_mention(user)))
        if warning_msg is not None:
            _schedule_delete(context, warning_msg.chat_id, warning_msg.message_id,
                             config.WARNING_DELETE_DELAY)
        if deleted:
            raise ApplicationHandlerStop
        return

    # ---------- REKLAMA / HAVOLA ----------
    has_link, link_reason = message_has_link(message)
    if not has_link:
        await _handle_text_spam(context, message)
        return

    logger.warning(f"🚫 SPAM LINK DETECTED: user {user.id} in chat {chat.id} ({link_reason})")

    deleted = True
    try:
        await message.delete()
    except TelegramError as del_error:
        deleted = False
        logger.warning(f"Could not delete spam message: {del_error}")

    await db.increment_stat('blocked_links')
    warn_count = await db.add_warning(chat.id, user.id, user.username, user.first_name)
    await db.log_activity(user.id, user.username, user.first_name, chat.id,
                          chat.title or "Unknown", message_text, "spam_link",
                          f"blocked_warn_{warn_count}")

    # MUHIM: JAZO XABARDAN OLDIN qo'llanadi.
    # Ilgari avval reply_text yuborilardi va Markdown buzilsa (masalan ism ichida "]")
    # kod xatoga uchib, ban/mute umuman bajarilmay qolardi.
    lang = await group_lang(chat.id)
    punishment = ""
    if warn_count <= 0:
        # Baza yozmadi — ogohlantirish soni noma'lum, jazo QO'LLANMAYDI
        logger.error(f"add_warning bazaga yozilmadi (user {user.id}) — jazo qo'llanmadi")
    elif warn_count >= config.MAX_WARNS:
        try:
            await context.bot.ban_chat_member(chat.id, user.id)
            await db.ban_user(user.id)
            await db.increment_stat('banned_users')
            punishment = t(lang, 'punish_ban')
            logger.info(f"🔨 User {user.id} BANNED from {chat.id}")
        except TelegramError as e:
            punishment = t(lang, 'punish_ban_failed')
            logger.error(f"Error banning user: {e}")
    elif warn_count == config.MAX_WARNS - 1:
        mute_until = get_uz_time() + timedelta(minutes=config.MUTE_DURATION_MINUTES)
        try:
            await context.bot.restrict_chat_member(
                chat.id, user.id, ChatPermissions(can_send_messages=False),
                until_date=int(mute_until.timestamp()))
            await db.increment_stat('muted_users')
            punishment = t(lang, 'punish_mute', minutes=config.MUTE_DURATION_MINUTES)
            logger.info(f"🔇 User {user.id} MUTED in {chat.id} for {config.MUTE_DURATION_MINUTES} min")
        except TelegramError as e:
            punishment = t(lang, 'punish_mute_failed')
            logger.error(f"Error muting user: {e}")

    user_mention = get_user_mention(user)
    group_title = safe_md(chat.title or "—")
    if warn_count <= 0:
        text = t(lang, 'link_removed', user=user_mention, group=group_title)
    else:
        head = "⛔" if warn_count >= config.MAX_WARNS else "⚠️"
        text = t(lang, 'warning', icon=head, user=user_mention, count=warn_count,
                 limit=config.MAX_WARNS, punishment=punishment, group=group_title)

    warning_msg = await safe_reply(message, text)
    if warning_msg is not None:
        _schedule_delete(context, warning_msg.chat_id, warning_msg.message_id,
                         config.WARNING_DELETE_DELAY)

    if deleted:
        raise ApplicationHandlerStop


@error_handler
async def new_member_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.new_chat_members:
        return

    chat = update.message.chat
    group_title = safe_md(chat.title or "guruh")

    bot_id = await get_bot_id(context)
    bot_added = bot_id is not None and any(
        member.id == bot_id for member in update.message.new_chat_members
    )

    if bot_added and update.message.from_user:
        # Til hali tanlanmagan bo'lsa, botni qo'shgan odamning Telegram tili olinadi
        try:
            if await db.get_group_lang(chat.id) is None:
                adder_lang = user_lang(update.message.from_user)
                if await db.set_group_lang(chat.id, chat.title or "Unknown", adder_lang):
                    _group_lang[chat.id] = adder_lang
        except Exception as e:
            logger.warning(f"Guruh tili tanlanmadi ({chat.id}): {e}")

    lang = await group_lang(chat.id)

    if bot_added:
        logger.info(f"🤖 Bot added to group {chat.id} - refreshing admin list")
        await admin_manager.refresh_admins(context.bot, chat.id)

        try:
            bot_member = await context.bot.get_chat_member(chat.id, bot_id)
            if bot_member.status == 'administrator':
                if bot_member.can_delete_messages and bot_member.can_restrict_members:
                    setup_text = t(lang, 'setup_ok', limit=config.MAX_WARNS, days=config.WARN_TTL_DAYS)
                else:
                    setup_text = t(lang, 'setup_rights')
            else:
                setup_text = t(lang, 'setup_not_admin')

            setup_msg = await safe_reply(update.message, setup_text)
            if setup_msg is not None:
                _schedule_delete(context, setup_msg.chat_id, setup_msg.message_id, 60)
        except TelegramError as e:
            logger.error(f"Error sending setup instructions: {e}")

    for new_member in update.message.new_chat_members:
        if new_member.is_bot:
            continue

        welcome_msg = await safe_reply(
            update.message,
            t(lang, 'welcome_member', user=get_user_mention(new_member), group=group_title))
        if welcome_msg is not None:
            _schedule_delete(context, welcome_msg.chat_id, welcome_msg.message_id, 15)

        # count_message=False: guruhga kirish "xabar" emas
        await db.update_user(new_member.id, new_member.username, new_member.first_name,
                            count_message=False)

    try:
        await update.message.delete()
    except TelegramError:
        pass
