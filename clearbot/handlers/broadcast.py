"""Hammaga xabar tarqatish."""
import asyncio
import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import BadRequest, Forbidden, RetryAfter, TelegramError
from telegram.ext import ContextTypes

from clearbot.admins import admin_only, error_handler, is_bot_admin
from clearbot.config import config
from clearbot.database import db
from clearbot.utils import format_uz_time, safe_md, safe_reply

logger = logging.getLogger(__name__)


@admin_only
@error_handler
async def broadcast_menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    groups = await db.get_active_groups()
    users = await db.get_all_users()

    keyboard = [
        [InlineKeyboardButton(f"📢 Guruhlarga ({len(groups)} ta)", callback_data="broadcast_groups")],
        [InlineKeyboardButton(f"👥 Foydalanuvchilarga ({len(users)} ta)", callback_data="broadcast_users")],
        [InlineKeyboardButton(f"🌐 Barchaga ({len(groups) + len(users)} ta)", callback_data="broadcast_all")],
        [InlineKeyboardButton("❌ Bekor qilish", callback_data="admin")]
    ]

    await query.edit_message_text("📢 **XABAR YUBORISH**\n\nXabarni qayerga yuborishni tanlang:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')


@admin_only
@error_handler
async def broadcast_groups_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    groups = await db.get_active_groups()
    keyboard = [[InlineKeyboardButton("❌ Bekor qilish", callback_data="admin")]]

    await query.edit_message_text(
        f"📢 **GURUHLARGA XABAR YUBORISH**\n\n"
        f"📊 Faol guruhlar: **{len(groups)}** ta\n\n"
        f"📝 Endi menga **shaxsiy xabar** sifatida yubormoqchi bo'lgan xabaringizni yuboring.\n\n"
        f"ℹ️ Rasm, video, audio va boshqa media ham qo'llab-quvvatlanadi.\n\n"
        f"❌ Bekor qilish: /cancel",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='Markdown'
    )

    context.user_data['broadcast_mode'] = 'groups'


@admin_only
@error_handler
async def broadcast_users_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    users = await db.get_all_users()
    keyboard = [[InlineKeyboardButton("❌ Bekor qilish", callback_data="admin")]]

    await query.edit_message_text(
        f"👥 **FOYDALANUVCHILARGA XABAR YUBORISH**\n\n"
        f"📊 Foydalanuvchilar: **{len(users)}** ta\n\n"
        f"📝 Endi menga **shaxsiy xabar** sifatida yubormoqchi bo'lgan xabaringizni yuboring.\n\n"
        f"ℹ️ Rasm, video, audio va boshqa media ham qo'llab-quvvatlanadi.\n\n"
        f"❌ Bekor qilish: /cancel",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='Markdown'
    )

    context.user_data['broadcast_mode'] = 'users'


@admin_only
@error_handler
async def broadcast_all_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    groups = await db.get_active_groups()
    users = await db.get_all_users()
    total = len(groups) + len(users)

    keyboard = [[InlineKeyboardButton("❌ Bekor qilish", callback_data="admin")]]

    await query.edit_message_text(
        f"🌐 **HAMMAGA XABAR YUBORISH**\n\n"
        f"📊 Jami: **{total}** ta (guruhlar + foydalanuvchilar)\n"
        f"   • Guruhlar: **{len(groups)}** ta\n"
        f"   • Foydalanuvchilar: **{len(users)}** ta\n\n"
        f"📝 Endi menga **shaxsiy xabar** sifatida yubormoqchi bo'lgan xabaringizni yuboring.\n\n"
        f"ℹ️ Rasm, video, audio va boshqa media ham qo'llab-quvvatlanadi.\n\n"
        f"❌ Bekor qilish: /cancel",
        reply_markup=InlineKeyboardMarkup(keyboard),
        parse_mode='Markdown'
    )

    context.user_data['broadcast_mode'] = 'all'


@error_handler
async def cancel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.from_user:
        return
    if not is_bot_admin(update.message.from_user.id):
        return

    stopped = False
    if context.user_data.get('broadcast_running'):
        # Ketayotgan tarqatishni ham to'xtatamiz. Ilgari faqat rejim tozalanardi
        # va boshlanib ketgan broadcast'ni hech qanday yo'l bilan to'xtatib bo'lmasdi.
        context.user_data['broadcast_cancel'] = True
        stopped = True

    if context.user_data.get('broadcast_mode'):
        context.user_data['broadcast_mode'] = None
        stopped = True

    if stopped:
        await safe_reply(update.message, "❌ Amal bekor qilindi.")


async def run_broadcast_task(bot, from_chat_id, message_id, broadcast_mode, user_data):
    try:
        await _run_broadcast(bot, from_chat_id, message_id, broadcast_mode, user_data)
    except Exception as e:
        logger.exception(f"Broadcast task failed: {e}")
        try:
            await bot.send_message(chat_id=from_chat_id, text="❌ Broadcast vaqtida xatolik yuz berdi.", parse_mode='Markdown')
        except TelegramError:
            pass
    finally:
        # Flag har qanday holatda tozalanadi — keyingi broadcast bloklanib qolmaydi
        if user_data is not None:
            user_data['broadcast_running'] = False
            user_data['broadcast_cancel'] = False


# Manba xabarga tegishli xatolar — HAR BIR manzil uchun qaytadi.
_SOURCE_ERROR_MARKERS = (
    'message to copy not found', 'message to forward not found',
    'message_id_invalid', 'message identifier is not specified',
    "message can't be copied", 'message is too long',
    'message text is empty', 'media_empty',
)


# Manzil haqiqatan yo'q / botni bloklagan — ro'yxatdan chiqarish o'rinli.
_DEAD_TARGET_MARKERS = (
    'chat not found', 'bot was kicked', 'bot is not a member',
    'user is deactivated', 'bot was blocked by the user',
    "can't initiate conversation", "can't talk to bots",
    'user not found', 'peer_id_invalid', 'chat_write_forbidden',
    'group chat was deactivated', 'the group chat was deleted',
)


def _classify_broadcast_error(err) -> str:
    """Broadcast xatosining turini aniqlaydi.

    'source'    — muammo YUBORILAYOTGAN xabarda (masalan admin uni o'chirib yuborgan).
                  Bu xato har bir manzil uchun qaytadi. Ilgari shu holatda BARCHA
                  guruhlar bazadan faolsizlantirilardi — bitta xato butun ro'yxatni
                  o'chirardi. Endi hech narsa o'chirilmaydi, tarqatish to'xtatiladi.
    'dead'      — manzil haqiqatan yo'q yoki botni bloklagan.
    'transient' — vaqtinchalik xato: hech narsa o'chirilmaydi.
    """
    msg = str(err).lower()
    if any(m in msg for m in _SOURCE_ERROR_MARKERS):
        return 'source'
    if any(m in msg for m in _DEAD_TARGET_MARKERS):
        return 'dead'
    if isinstance(err, Forbidden):
        return 'dead'
    return 'transient'


async def _report_broadcast_abort(status_message, reason: str, sent: int = 0, total: int = 0) -> None:
    text = (
        "🛑 **XABAR TARQATISH TO'XTATILDI**\n\n"
        "Yuborilayotgan xabarning o'zida muammo bor (o'chirilgan yoki nusxalab bo'lmaydi).\n\n"
        f"📤 To'xtashdan oldin yuborilgan: **{sent}/{total}**\n"
        "✅ **Hech bir guruh/foydalanuvchi ro'yxatdan chiqarilmadi.**\n\n"
        "Xabarni qayta yuborib ko'ring.\n\n"
        f"`{safe_md(reason[:200])}`"
    )
    try:
        await status_message.edit_text(text, parse_mode='Markdown')
    except TelegramError as e:
        logger.error(f"Abort hisobotini yuborib bo'lmadi: {e}")


async def _broadcast_send(bot, target_id, from_chat_id, message_id) -> None:
    """Bitta manzilga yuboradi. Telegram rate-limit so'rasa kutib bir marta qayta uriniladi."""
    try:
        await bot.copy_message(chat_id=target_id, from_chat_id=from_chat_id, message_id=message_id)
    except RetryAfter as e:
        wait = min(float(getattr(e, 'retry_after', 5) or 5) + 1, 60)
        logger.warning(f"⏳ Rate limit: {wait:.0f}s kutib qayta urinamiz ({target_id})")
        await asyncio.sleep(wait)
        await bot.copy_message(chat_id=target_id, from_chat_id=from_chat_id, message_id=message_id)


def _broadcast_cancelled(user_data) -> bool:
    return bool(user_data is not None and user_data.get('broadcast_cancel'))


async def _run_broadcast(bot, from_chat_id, message_id, broadcast_mode, user_data=None):
    groups = []
    users = []

    if broadcast_mode in ['groups', 'all']:
        groups = await db.get_active_groups()

    if broadcast_mode in ['users', 'all']:
        users = await db.get_all_users()

    total = len(groups) + len(users)

    if total == 0:
        await bot.send_message(chat_id=from_chat_id, text="❌ Xabar yuborish uchun manzillar topilmadi.", parse_mode='Markdown')
        return

    status_message = await bot.send_message(chat_id=from_chat_id, text=f"📤 Yuborilmoqda: 0/{total}", parse_mode='Markdown')

    success_count = 0
    fail_count = 0
    failed_list = []
    last_update_time = asyncio.get_event_loop().time()
    abort_reason = None
    cancelled = False

    for index, (chat_id, title) in enumerate(groups, 1):
        if _broadcast_cancelled(user_data):
            cancelled = True
            break
        try:
            await _broadcast_send(bot, chat_id, from_chat_id, message_id)
            success_count += 1
            logger.info(f"Broadcast sent to group {title} ({chat_id})")
        except (Forbidden, BadRequest) as e:
            kind = _classify_broadcast_error(e)
            fail_count += 1
            failed_list.append(('group', title, str(e), kind))
            if kind == 'source':
                abort_reason = str(e)
                logger.error(f"🛑 Broadcast to'xtatildi — manba xabarda muammo: {e}")
                break
            if kind == 'dead':
                await db.deactivate_group(chat_id)
            logger.warning(f"Failed to send to group {title} ({kind}): {e}")
        except TelegramError as e:
            fail_count += 1
            failed_list.append(('group', title, str(e), 'transient'))
            logger.error(f"Telegram error for group {title}: {e}")

        now = asyncio.get_event_loop().time()
        if now - last_update_time > 5:
            try:
                await status_message.edit_text(f"📤 Yuborilmoqda: {index}/{total}\n✅ Muvaffaqiyatli: {success_count}\n❌ Xatolik: {fail_count}", parse_mode='Markdown')
                last_update_time = now
            except TelegramError:
                pass

        await asyncio.sleep(config.BROADCAST_DELAY)

    if abort_reason:
        await _report_broadcast_abort(status_message, abort_reason, success_count, total)
        return

    for index, (user_id, username, first_name) in enumerate(users, len(groups) + 1):
        if _broadcast_cancelled(user_data):
            cancelled = True
            break
        try:
            await _broadcast_send(bot, user_id, from_chat_id, message_id)
            success_count += 1
            # Yetdi — 'reachable' deb belgilaymiz (keyingi broadcastlarda tez topiladi)
            await db.set_reachable(user_id, True)
            logger.info(f"Broadcast sent to user {username or first_name} ({user_id})")
        except (Forbidden, BadRequest) as e:
            kind = _classify_broadcast_error(e)
            fail_count += 1
            failed_list.append(('user', username or first_name or str(user_id), str(e), kind))
            if kind == 'source':
                abort_reason = str(e)
                logger.error(f"🛑 Broadcast to'xtatildi — manba xabarda muammo: {e}")
                break
            if kind == 'dead':
                # Haqiqatan yetib bo'lmaydi — ro'yxatdan chiqaramiz.
                # Vaqtinchalik xatoda ESA chiqarmaymiz (ilgari chiqarilardi va
                # odam boshqa hech qachon xabar olmasdi).
                await db.set_reachable(user_id, False)
            logger.warning(f"Failed to send to user {user_id} ({kind}): {e}")
        except TelegramError as e:
            fail_count += 1
            failed_list.append(('user', username or first_name or str(user_id), str(e), 'transient'))
            logger.error(f"Telegram error for user {user_id}: {e}")

        now = asyncio.get_event_loop().time()
        if now - last_update_time > 5:
            try:
                await status_message.edit_text(f"📤 Yuborilmoqda: {index}/{total}\n✅ Muvaffaqiyatli: {success_count}\n❌ Xatolik: {fail_count}", parse_mode='Markdown')
                last_update_time = now
            except TelegramError:
                pass

        await asyncio.sleep(config.BROADCAST_DELAY)

    if abort_reason:
        await _report_broadcast_abort(status_message, abort_reason, success_count, total)
        return

    await db.increment_stat('broadcasts_sent', success_count)

    head = "🛑 **XABAR TARQATISH BEKOR QILINDI**" if cancelled else "✅ **XABAR YUBORILDI**"
    result_text = f"{head}\n\n📊 Jami: **{total}**\n✅ Muvaffaqiyatli: **{success_count}**\n❌ Xatolik: **{fail_count}**\n\n"

    if broadcast_mode == 'all':
        result_text += f"📢 Guruhlar: **{len(groups)}** ta\n👥 Foydalanuvchilar: **{len(users)}** ta\n\n"

    result_text += f"🕐 {format_uz_time()}"

    if failed_list:
        result_text += f"\n\n❌ **Xatolik bo'lganlar ({len(failed_list)} ta):**\n"

        # Sabab xato MATNIDAN emas, tasniflangan TURIDAN olinadi.
        # Ilgari "'Forbidden' in error" tekshirilardi, lekin str(Forbidden(...)) ichida
        # "Forbidden" so'zi yo'q — shuning uchun har doim "Xatolik" chiqardi.
        for type_, name, error, kind in failed_list[:15]:
            emoji = "📢" if type_ == 'group' else "👤"
            name_escaped = safe_md(name[:30])
            low = error.lower()

            if 'blocked by the user' in low:
                reason = "Bot bloklangan"
            elif 'bot was kicked' in low or 'bot is not a member' in low:
                reason = "Bot guruhdan chiqarilgan"
            elif 'chat not found' in low or 'user not found' in low:
                reason = "Topilmadi"
            elif 'deactivated' in low:
                reason = "Akkaunt o'chirilgan"
            elif kind == 'dead':
                reason = "Yetib bormadi"
            else:
                reason = "Vaqtinchalik xato"

            result_text += f"{emoji} {name_escaped} - {reason}\n"

        if len(failed_list) > 15:
            result_text += f"\n... va yana {len(failed_list) - 15} ta"

    await status_message.edit_text(result_text, parse_mode='Markdown')
    logger.info(f"Broadcast completed: {success_count}/{total} successful")
