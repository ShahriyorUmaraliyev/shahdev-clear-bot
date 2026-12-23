"""Bot egasining admin paneli."""
import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from clearbot.admins import admin_manager, admin_only, error_handler
from clearbot.config import config, UZ_TZ
from clearbot.database import db
from clearbot.flood import flood_control
from clearbot.utils import format_uz_time, safe_md, safe_reply

logger = logging.getLogger(__name__)


@admin_only
@error_handler
async def admin_panel_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    keyboard = [
        [InlineKeyboardButton("📊 Statistika", callback_data="stats")],
        [
            InlineKeyboardButton("📋 Guruhlar", callback_data="groups_list"),
            InlineKeyboardButton("👥 Foydalanuvchilar", callback_data="users_count")
        ],
        [InlineKeyboardButton("📢 Xabar yuborish", callback_data="broadcast_menu")],
        [InlineKeyboardButton("🔙 Orqaga", callback_data="back")]
    ]

    await query.edit_message_text("🔧 **ADMIN PANEL**\n\nQuyidagi bo'limlardan birini tanlang:", reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')


@admin_only
@error_handler
async def stats_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    stats = await db.get_stats()
    flood_stats = flood_control.get_stats()

    stats_text = (
        "📊 **BOT STATISTIKASI**\n\n"
        "👥 **Foydalanuvchilar:**\n"
        f"   • Bot ko'rgan: **{stats['users']:,}** ta\n"
        f"   • Obunachi (xabar yetadi): **{stats.get('subscribers', 0):,}** ta\n"
        f"   • Banlangan: **{stats.get('banned_users', 0):,}** ta\n\n"
        "💬 **Guruhlar:**\n"
        f"   • Faol: **{stats['groups']:,}** ta\n\n"
        "📨 **Xabarlar:**\n"
        f"   • Jami: **{stats['total_messages']:,}** ta\n"
        f"   • Bloklangan linklar: **{stats.get('blocked_links', 0):,}** ta\n\n"
        "⚠️ **Ogohlantirishlar:**\n"
        f"   • Jami: **{stats.get('total_warnings', 0):,}** ta\n"
        f"   • Mute qilingan: **{stats.get('muted_users', 0):,}** ta\n\n"
        "📢 **Broadcast:**\n"
        f"   • Yuborilgan: **{stats.get('broadcasts_sent', 0):,}** ta\n\n"
        "🔄 **Flood Control:**\n"
        f"   • Kuzatilayotgan: **{flood_stats['tracked_users']}** user\n\n"
        f"🕐 Yangilangan: {format_uz_time()}"
    )

    keyboard = [[InlineKeyboardButton("🔙 Admin Panel", callback_data="admin")]]
    await query.edit_message_text(stats_text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')


@admin_only
@error_handler
async def groups_list_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    groups = await db.get_active_groups()

    if not groups:
        text = "📋 **GURUHLAR RO'YXATI**\n\n❌ Hozircha faol guruhlar yo'q."
    else:
        # Guruh nomi qalqonlanadi: nomida "_" yoki "[" bo'lgan guruh
        # ilgari butun panelni ishdan chiqarardi (BadRequest: can't parse entities)
        groups_text = "\n".join([f"{i}. {safe_md(title)}" for i, (_, title) in enumerate(groups[:25], 1)])
        text = f"📋 **GURUHLAR RO'YXATI**\n\nJami: **{len(groups)}** ta faol guruh\n\n{groups_text}"
        if len(groups) > 25:
            text += f"\n\n... va yana **{len(groups) - 25}** ta guruh"

    keyboard = [[InlineKeyboardButton("🔙 Admin Panel", callback_data="admin")]]
    await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')


@admin_only
@error_handler
async def users_count_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()

    try:
        async with db.get_connection() as conn:
            cursor = await conn.execute('SELECT COUNT(*) as count FROM users')
            row = await cursor.fetchone()
            total_users = row['count'] if row else 0

            cursor = await conn.execute('''
                SELECT user_id, username, first_name, message_count, warn_count, is_banned, updated_at
                FROM users ORDER BY updated_at DESC LIMIT 10
            ''')
            users = await cursor.fetchall()

        if total_users == 0:
            text = "👥 **FOYDALANUVCHILAR**\n\nHali hech kim yo'q."
        else:
            text = f"👥 **FOYDALANUVCHILAR** ({total_users:,} ta)\n\n"

            for i, user in enumerate(users, 1):
                username = user['username'] or user['first_name'] or "Unknown"
                username_escaped = safe_md(username)
                msg_count = user['message_count']
                banned = "🚫" if user['is_banned'] else ""

                text += f"{i}. {username_escaped} {banned}\n   💬 {msg_count} xabar\n"

            if total_users > 10:
                text += f"\n... va yana {total_users - 10:,} ta\n"

            text += "\n💡 To'liq ro'yxat: /users"

        keyboard = [[InlineKeyboardButton("🔙 Admin Panel", callback_data="admin")]]
        await query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')

    except Exception as e:
        logger.error(f"Error in users_count_handler: {e}")
        await query.edit_message_text("❌ Xatolik yuz berdi.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Orqaga", callback_data="admin")]]), parse_mode='Markdown')


@admin_only
@error_handler
async def activity_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return

    args = context.args
    hours = 1
    if args and args[0].isdigit():
        hours = min(int(args[0]), 24)

    activities = await db.get_recent_activity(hours=hours, limit=50)

    if not activities:
        await safe_reply(update.message, f"📊 **ACTIVITY LOG**\n\nOxirgi {hours} soatda faoliyat yo'q.")
        return

    text = f"📊 **ACTIVITY LOG** (Oxirgi {hours} soat)\n\n"

    for i, act in enumerate(activities[:20], 1):
        # DIQQAT: bu yerdagi matnlar SPAMMERNING O'ZI yozgan matn.
        # Ilgari qalqonlanmasdi va spammer "[bosing](http://evil.com)" yozsa,
        # bot o'sha havolani adminning chatida bosiladigan qilib ko'rsatardi
        # (yoki butun /activity "can't parse entities" bilan ishdan chiqardi).
        username = safe_md(act['username'] or act['first_name'] or "Unknown")
        action = safe_md(act['action_taken'])
        chat_title = safe_md(act['chat_title'])
        raw_text = act['message_text'] or "—"
        msg_preview = safe_md((raw_text[:30] + "...") if len(raw_text) > 30 else raw_text)
        try:
            ts = act['timestamp']
            dt_utc = ts if isinstance(ts, datetime) else datetime.strptime(str(ts).split('.')[0], '%Y-%m-%d %H:%M:%S')
            if dt_utc.tzinfo is None:
                dt_utc = dt_utc.replace(tzinfo=ZoneInfo('UTC'))
            timestamp = dt_utc.astimezone(UZ_TZ).strftime('%d.%m.%Y %H:%M:%S')
        except Exception:
            timestamp = safe_md(str(act['timestamp']).split('.')[0])

        text += f"{i}. **{username}** | {chat_title}\n   💬 {msg_preview}\n   ⚡ {action} | {timestamp}\n\n"

    if len(activities) > 20:
        text += f"... va yana {len(activities) - 20} ta faoliyat\n\n"

    text += f"📍 Jami: **{len(activities)}** ta faoliyat\n⏰ Yangilangan: {format_uz_time(format_str='%H:%M:%S')}"

    await safe_reply(update.message, text)


@admin_only
@error_handler
async def users_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return

    try:
        async with db.get_connection() as conn:
            cursor = await conn.execute('''
                SELECT COUNT(*) as total_users, SUM(message_count) as total_messages, SUM(is_banned) as banned_count 
                FROM users
            ''')
            stats_row = await cursor.fetchone()
            total_users = stats_row['total_users'] if stats_row else 0
            total_messages = stats_row['total_messages'] if stats_row and stats_row['total_messages'] else 0
            banned_count = stats_row['banned_count'] if stats_row and stats_row['banned_count'] else 0

            cursor = await conn.execute('''
                SELECT user_id, username, first_name, message_count, warn_count, is_banned, created_at, updated_at
                FROM users ORDER BY updated_at DESC LIMIT 30
            ''')
            users = await cursor.fetchall()

        if total_users == 0:
            await update.message.reply_text("📊 **FOYDALANUVCHILAR**\n\nHali hech kim botdan foydalanmagan.", parse_mode='Markdown')
            return

        text = f"👥 **FOYDALANUVCHILAR** ({total_users} ta)\n\n"

        for i, user in enumerate(users, 1):
            username = user['username'] or user['first_name'] or "Unknown"
            msg_count = user['message_count']
            warns = user['warn_count']
            banned = "🚫" if user['is_banned'] else ""

            try:
                ts = user['updated_at']
                dt_utc = ts if isinstance(ts, datetime) else datetime.strptime(str(ts).split('.')[0], '%Y-%m-%d %H:%M:%S')
                if dt_utc.tzinfo is None:
                    dt_utc = dt_utc.replace(tzinfo=ZoneInfo('UTC'))
                dt_uz = dt_utc.astimezone(UZ_TZ)
                updated = dt_uz.strftime('%d.%m.%Y')
            except Exception:
                updated = str(user['updated_at']).split(' ')[0] if user['updated_at'] and ' ' in str(user['updated_at']) else (str(user['updated_at']) or "Unknown")

            username_escaped = safe_md(username)
            text += f"{i}. **{username_escaped}** {banned}\n   💬 {msg_count} xabar | ⚠️ {warns} ogohlantirish\n   📅 {updated}\n\n"

        if total_users > 30:
            text += f"... va yana {total_users - 30} ta foydalanuvchi\n\n"

        text += f"📊 **STATISTIKA:**\n• Jami foydalanuvchilar: {total_users:,}\n• Jami xabarlar: {total_messages:,}\n• Ban qilinganlar: {banned_count:,}\n⏰ {format_uz_time(format_str='%H:%M:%S')}"

        keyboard = [[InlineKeyboardButton("🔙 Admin Panel", callback_data="admin")]]
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(keyboard), parse_mode='Markdown')

    except Exception as e:
        logger.error(f"Error in users_handler: {e}")
        await update.message.reply_text("❌ Xatolik yuz berdi. Qayta urinib ko'ring.", parse_mode='Markdown')


@admin_only
@error_handler
async def refresh_admins_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return

    groups = await db.get_active_groups()
    status_msg = await safe_reply(
        update.message, f"🔄 Admin ro'yxatlari fonda yangilanmoqda ({len(groups)} guruh)...")

    async def _job():
        """Fonda ishlaydi: ilgari bu sikl butun botni bloklab turardi
        (100 guruh x pauza), pauzasiz esa Telegram flood-limitiga tushardi."""
        success = 0
        failed = 0
        for chat_id, title in groups:
            try:
                # MUHIM: refresh_admins() xato bo'lsa False qaytaradi.
                # Ilgari javob o'qilmasdi va hisobot har doim "50/50" deb yolg'on yozardi.
                if await admin_manager.refresh_admins(context.bot, chat_id):
                    success += 1
                else:
                    failed += 1
            except Exception as e:
                failed += 1
                logger.error(f"Failed to refresh admins for {title}: {e}")
            await asyncio.sleep(config.ADMIN_REFRESH_DELAY)

        stats = admin_manager.get_stats()
        result_text = (
            f"{'✅' if failed == 0 else '⚠️'} **ADMIN RO'YXATLARI YANGILANDI**\n\n"
            f"📊 Muvaffaqiyatli: {success}/{len(groups)}\n"
            f"❌ Xatolik: {failed}\n"
            f"👥 Keshdagi adminlar: {stats['total_admins']}"
        )
        if status_msg is not None:
            try:
                await status_msg.edit_text(result_text, parse_mode='Markdown')
            except TelegramError as e:
                logger.warning(f"Hisobotni tahrirlab bo'lmadi: {e}")
        logger.info(f"Manual admin refresh completed: {success}/{len(groups)} groups, {failed} xato")

    context.application.create_task(_job())
