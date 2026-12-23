"""Botni yig'ish va ishga tushirish."""
import asyncio
import logging
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    filters,
    MessageHandler,
)

from clearbot.admins import admin_manager
from clearbot.channels import _linked_chat
from clearbot.config import config, UZ_TZ
from clearbot.database import db
from clearbot.flood import flood_control
from clearbot.handlers.broadcast import (
    broadcast_all_handler,
    broadcast_groups_handler,
    broadcast_menu_handler,
    broadcast_users_handler,
    cancel_handler,
)
from clearbot.handlers.commands import unban_handler, unmute_handler, unwarn_handler
from clearbot.handlers.group import group_message_handler, new_member_handler
from clearbot.handlers.menu import back_handler, help_handler, lang_handler, start_handler
from clearbot.handlers.panel import (
    activity_handler,
    admin_panel_handler,
    groups_list_handler,
    refresh_admins_handler,
    stats_handler,
    users_count_handler,
    users_handler,
)
from clearbot.handlers.private import private_message_handler
from clearbot.state import _group_lang, _group_refresh, _group_start_reply, _prune_pm_caches
from clearbot.utils import format_uz_time, safe_md, safe_send

logger = logging.getLogger(__name__)


# Kritik xato haqida adminga ogohlantirish throttle'i (restart loop'da spam bo'lmasligi uchun)
_critical_alert_ts = 0.0


_CRITICAL_ALERT_INTERVAL = 600


async def cleanup_flood_data() -> None:
    await flood_control.cleanup()


async def post_init(application: Application) -> None:
    try:
        config.validate()
        await db.init()

        try:
            bot_info = await application.bot.get_me()
            admin_manager._bot_id = bot_info.id
            logger.info(f"✅ Bot ID cached: {bot_info.id}")
        except Exception as e:
            logger.error(f"Could not cache bot ID: {e}")

        groups = await db.get_active_groups()

        async def _initial_admin_refresh():
            """Admin ro'yxatlarini FONDA yuklaydi.

            Guruhlar orasida pauza bor (Telegram rate-limit). Fonda bajarilgani uchun
            100 ta guruhda ham bot darhol ishlashni boshlaydi, kutib turmaydi.
            """
            refreshed = 0
            for chat_id, title in groups:
                try:
                    if await admin_manager.refresh_admins(application.bot, chat_id):
                        refreshed += 1
                except Exception as e:
                    logger.warning(f"Could not refresh admins for {title}: {e}")
                await asyncio.sleep(config.ADMIN_REFRESH_DELAY)
            logger.info(f"✅ Admin lists refreshed for {refreshed}/{len(groups)} groups")

        logger.info(f"🔄 Admin ro'yxatlari fonda yuklanmoqda ({len(groups)} guruh)...")
        # Task'ga havola saqlanadi — aks holda garbage-collect bo'lib ketishi mumkin
        application.bot_data['initial_refresh_task'] = asyncio.create_task(_initial_admin_refresh())

        # Startup xabari: agar bot qayta-qayta qulab tushsa (Restart=always),
        # admin har 5 sekundda xabar olmasligi uchun 10 daqiqalik throttle.
        try:
            now_ts = int(datetime.now(tz=ZoneInfo('UTC')).timestamp())
            last_notify = await db.get_stat('last_startup_notify')
            if now_ts - last_notify > 600:
                await db.set_stat('last_startup_notify', now_ts)
                startup_msg = f"🚀 **BOT ISHGA TUSHDI**\n\n✅ Guruhlar: {len(groups)} ta\n✅ Adminlar fonda yuklanmoqda\n⏰ {format_uz_time()}\n\nBot muvaffaqiyatli ishga tushdi."
                await application.bot.send_message(chat_id=config.ADMIN_ID, text=startup_msg, parse_mode='Markdown')
                logger.info("✅ Startup notification sent")
            else:
                logger.warning("⚠️ Startup xabari yuborilmadi — bot yaqinda allaqachon ishga tushgan (restart loop?)")
        except Exception as e:
            logger.warning(f"Could not send startup notification: {e}")

        async def cleanup_activity_job():
            deleted = await db.cleanup_old_activity(days=7)
            if deleted:
                logger.info(f"🧹 Activity log: {deleted} ta eski yozuv o'chirildi")
            # Muddati o'tgan ogohlantirishlar ham tozalanadi
            warns = await db.cleanup_old_warnings()
            if warns:
                logger.info(f"🧹 Ogohlantirishlar: {warns} ta muddati o'tgan yozuv o'chirildi")

        async def backup_job():
            await db.backup()

        async def refresh_all_admins():
            groups = await db.get_active_groups()
            active_ids = [chat_id for chat_id, _ in groups]
            refreshed = 0
            for chat_id in active_ids:
                # Keshi hali yangi bo'lsa API ni bezovta qilmaymiz
                if admin_manager.is_fresh(chat_id):
                    continue
                try:
                    if await admin_manager.refresh_admins(application.bot, chat_id):
                        refreshed += 1
                except Exception as e:
                    logger.warning(f"Admin yangilash xatosi (chat {chat_id}): {e}")
                # MUHIM: guruhlar orasida pauza. Ilgari pauza yo'q edi va 100 guruhda
                # har 10 daqiqada 100 ta so'rov birdan ketib, Telegram flood deb hisoblardi.
                await asyncio.sleep(config.ADMIN_REFRESH_DELAY)

            if refreshed:
                logger.info(f"🔄 Adminlar yangilandi: {refreshed} guruh")

            # Memory leak oldini olish: o'lik guruhlar keshini tozalaymiz
            admin_manager.prune(active_ids)
            active_set = set(active_ids)
            for cache in (_group_refresh, _linked_chat, _group_start_reply, _group_lang):
                for cid in list(cache.keys()):
                    if cid not in active_set:
                        del cache[cid]
            _prune_pm_caches()

        scheduler = AsyncIOScheduler(timezone=UZ_TZ)
        scheduler.add_job(cleanup_flood_data, 'interval', minutes=config.FLOOD_CLEANUP_MINUTES)
        scheduler.add_job(cleanup_activity_job, 'interval', hours=24)
        scheduler.add_job(refresh_all_admins, 'interval', minutes=10)
        # Har kuni 03:17 da bazaning nusxasi olinadi (oxirgi BACKUP_KEEP ta saqlanadi)
        scheduler.add_job(backup_job, 'cron', hour=3, minute=17)
        scheduler.start()

        # Ishga tushganda nusxa olamiz, lekin faqat oxirgisi 6 soatdan eski bo'lsa —
        # tez-tez restart kunlik nusxalarni o'chirib yubormasligi uchun
        await db.backup(only_if_older_than=6 * 3600)

        # Scheduler garbage-collect bo'lib ketmasligi uchun application'da saqlaymiz
        application.bot_data['scheduler'] = scheduler

        logger.info("✅ Scheduler started")
        logger.info("✅ Bot initialization completed")

    except Exception as e:
        logger.exception(f"❌ Error during initialization: {e}")
        sys.exit(1)


async def post_shutdown(application: Application) -> None:
    """Bot to'xtaganda scheduler va baza ulanishini tartibli yopadi."""
    task = application.bot_data.get('initial_refresh_task')
    if task is not None and not task.done():
        # Ilgari bekor qilinmasdi va bot o'chganda "Task was destroyed" ogohlantirishi chiqardi
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass

    scheduler = application.bot_data.get('scheduler')
    if scheduler is not None:
        try:
            scheduler.shutdown(wait=False)
            logger.info("✅ Scheduler to'xtatildi")
        except Exception as e:
            logger.warning(f"Scheduler to'xtatishda xato: {e}")
    await db.close()


async def error_callback(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    error = context.error
    error_type = type(error).__name__
    error_msg = str(error)

    # PTB v20+ da "Unauthorized" klassi YO'Q — u o'lik satr edi.
    # Haqiqiy kritik holat: token noto'g'ri yoki bekor qilingan.
    is_critical = error_type in ('InvalidToken',) or '401' in error_msg

    # Conflict = bir token ostida IKKI bot instansi ishlamoqda (deploy muammosi).
    if 'Conflict' in error_type:
        logger.error(f"🚨 CONFLICT: bir token ostida bir nechta bot instansi ishlayotgan bo'lishi mumkin! {error_msg}")
        return

    # Oddiy tarmoq/ulanish xatolari — adminni spamlamaymiz
    if error_type in ('NetworkError', 'TimedOut', 'ReadError', 'RemoteProtocolError'):
        logger.warning(f"⚠️ Oddiy tarmoq/ulanish xatosi: {error_type} - {error_msg}")
        return

    if is_critical:
        logger.error(f"🚨 KRITIK: {error_type} - {error_msg} — bot token/ruxsatini tekshiring!")

        global _critical_alert_ts
        now = asyncio.get_event_loop().time()
        if now - _critical_alert_ts < _CRITICAL_ALERT_INTERVAL:
            return
        _critical_alert_ts = now

        # DIQQAT: xato matni safe_md bilan tozalanadi va safe_send zaxira yo'li bor.
        # Ilgari matn qalqonlanmasdi: "message_id_invalid" kabi xatodagi "_" belgisi
        # tufayli ogohlantirishning O'ZI yuborilmay qolardi.
        alert_text = (
            f"🚨 **KRITIK BOT XATOLIGI**\n\n"
            f"⚠️ Turi: `{safe_md(error_type)}`\n"
            f"📝 Xabar: {safe_md(error_msg[:200])}\n"
            f"⏰ {format_uz_time()}\n\n"
            f"❗️ Bot ishlay olmayapti — token yoki ruxsatlarni darhol tekshiring."
        )
        if await safe_send(context.bot, config.ADMIN_ID, alert_text) is not None:
            logger.info(f"✅ Critical error alert sent: {error_type}")
        return

    # MAXFIYLIK: butun update obyektini logga yozmaymiz — unda xabar matni bo'ladi
    # va bu LOG_MESSAGE_TEXT=false va'dasiga qarshi. Faqat kim/qayerda yoziladi.
    where = "—"
    if isinstance(update, Update):
        chat = update.effective_chat
        user = update.effective_user
        where = f"update_id={update.update_id}, chat={chat.id if chat else '—'}, user={user.id if user else '—'}"
    logger.error(f"Handler xatosi ({where}): {error_type}", exc_info=error)


def main() -> None:
    logger.info("=" * 60)
    logger.info("🚀 Starting Professional Anti-Spam Bot - PRODUCTION")
    logger.info("=" * 60)

    try:
        config.validate()
    except ValueError as e:
        logger.error(f"❌ Configuration error: {e}")
        sys.exit(1)

    logger.info(f"✅ Admin ID: {config.ADMIN_ID} (jami adminlar: {len(config.ADMIN_IDS)})")
    logger.info(f"✅ Bot Username: {config.BOT_USERNAME}")
    logger.info(f"✅ Database: {config.DB_FILE}")
    logger.info(f"✅ Backup: {config.BACKUP_DIR} (oxirgi {config.BACKUP_KEEP} ta)")
    logger.info(f"✅ @mention bloklash: {'HA' if config.BLOCK_MENTIONS else 'YO\'Q (faqat reklama konteksti)'}")
    logger.info(f"✅ Xabar matnini log qilish: {'HA' if config.LOG_MESSAGE_TEXT else 'YO\'Q (maxfiylik)'}")
    logger.info("🔍 Bot will auto-clear conflicts on startup...")

    application = (
        Application.builder()
        .token(config.BOT_TOKEN)
        # PARALLEL ISHLOV: default holatda PTB bir vaqtda FAQAT BITTA xabarni
        # qayta ishlaydi (max_concurrent_updates=1). get_chat_member kabi so'rovlar
        # 0.2-0.5 sekund olgani uchun butun bot sekundiga 2-5 xabarga tushib qolardi.
        .concurrent_updates(True)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .read_timeout(30)
        .write_timeout(30)
        .connect_timeout(30)
        .pool_timeout(30)
        .build()
    )

    application.add_error_handler(error_callback)

    application.add_handler(CommandHandler("start", start_handler))
    application.add_handler(CommandHandler("activity", activity_handler))
    application.add_handler(CommandHandler("users", users_handler))
    application.add_handler(CommandHandler("refreshadmins", refresh_admins_handler))
    application.add_handler(CommandHandler("cancel", cancel_handler))
    application.add_handler(CommandHandler("unwarn", unwarn_handler))
    application.add_handler(CommandHandler("unban", unban_handler))
    application.add_handler(CommandHandler("unmute", unmute_handler))
    application.add_handler(CommandHandler("lang", lang_handler))

    application.add_handler(CallbackQueryHandler(admin_panel_handler, pattern="^admin$"))
    application.add_handler(CallbackQueryHandler(stats_handler, pattern="^stats$"))
    application.add_handler(CallbackQueryHandler(groups_list_handler, pattern="^groups_list$"))
    application.add_handler(CallbackQueryHandler(users_count_handler, pattern="^users_count$"))
    application.add_handler(CallbackQueryHandler(broadcast_menu_handler, pattern="^broadcast_menu$"))
    application.add_handler(CallbackQueryHandler(broadcast_groups_handler, pattern="^broadcast_groups$"))
    application.add_handler(CallbackQueryHandler(broadcast_users_handler, pattern="^broadcast_users$"))
    application.add_handler(CallbackQueryHandler(broadcast_all_handler, pattern="^broadcast_all$"))
    application.add_handler(CallbackQueryHandler(help_handler, pattern="^help$"))
    application.add_handler(CallbackQueryHandler(back_handler, pattern="^back$"))

    application.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, new_member_handler))
    application.add_handler(MessageHandler(filters.ChatType.PRIVATE & ~filters.COMMAND, private_message_handler))

    # MODERATSIYA — group=-1, ya'ni BARCHA boshqa handlerlardan OLDIN ishlaydi va
    # KOMANDALARNI HAM tekshiradi.
    # Ilgari "~filters.COMMAND" bor edi: "/reklama http://spam.com" kabi xabar
    # moderatsiyaga umuman tushmasdi — bu eng katta teshik edi.
    # Xizmat xabarlari (kirish/chiqish) chiqarib tashlanadi — ular uchun alohida handler bor.
    # Tahrirlangan (edited) xabarlar avtomatik qamraladi (effective_message).
    application.add_handler(
        MessageHandler(filters.ChatType.GROUPS & ~filters.StatusUpdate.ALL, group_message_handler),
        group=-1,
    )

    logger.info("✅ All handlers registered")
    logger.info("🟢 Bot is running...")
    logger.info("=" * 60)

    logger.info("🔄 Starting long-polling...")
    # drop_pending_updates=False (default): bot o'chganda kelgan xabarlar ham
    # ko'rib chiqiladi.
    # Webhook rejimi yo'q — PTB polling boshlanishida Telegram tomonidagi
    # webhook'ni o'zi o'chiradi, shuning uchun ziddiyat bo'lmaydi.
    application.run_polling(allowed_updates=Update.ALL_TYPES,
                            drop_pending_updates=config.DROP_PENDING_UPDATES)
