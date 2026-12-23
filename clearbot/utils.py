"""Yordamchi funksiyalar: Markdown, vaqt, xavfsiz xabar yuborish."""
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from telegram.error import BadRequest, TelegramError
from telegram.ext import ContextTypes
from telegram.helpers import escape_markdown

from clearbot.config import UZ_TZ

logger = logging.getLogger(__name__)


def get_user_mention(user) -> str:
    """Markdown-xavfsiz mention. Username bo'lsa @username, aks holda bosiladigan havola.

    DIQQAT: ism safe_md() bilan tozalanadi — aks holda "Ali](http://evil.com)" kabi ism
    botning o'z ogohlantirishini spam havolaga aylantirib yuboradi.
    """
    if user is None:
        return "Foydalanuvchi"
    if getattr(user, 'username', None):
        return f"@{safe_md(user.username)}"
    first_name = getattr(user, 'first_name', None) or "Foydalanuvchi"
    return f"[{safe_md(first_name)}](tg://user?id={user.id})"


# Markdown v1 "]" , "(" , ")" belgilarini QALQONLAY OLMAYDI.
# Shu sababli ismi "Ali](http://evil.com)" bo'lgan odam botning o'z xabari ichiga
# bosiladigan havola joylashi mumkin edi. Ularni butunlay olib tashlaymiz.
_MD_STRIP = str.maketrans({']': '', '(': '', ')': ''})


def safe_md(text) -> str:
    """Foydalanuvchi/guruh nomini Markdown ichiga qo'yishdan oldin tozalaydi."""
    return escape_markdown(str(text if text is not None else '').translate(_MD_STRIP))


def get_uz_time() -> datetime:
    return datetime.now(UZ_TZ)


def format_uz_time(dt: datetime = None, format_str: str = '%d.%m.%Y %H:%M:%S') -> str:
    if dt is None:
        dt = get_uz_time()
    elif dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo('UTC')).astimezone(UZ_TZ)
    else:
        dt = dt.astimezone(UZ_TZ)

    return dt.strftime(format_str)


_PLAIN = str.maketrans({'*': '', '_': '', '`': '', '[': '', ']': '', '\\': ''})


def plain_text(text: str) -> str:
    """Markdown belgilarini olib tashlaydi (zaxira variant uchun)."""
    return text.translate(_PLAIN)


async def safe_reply(message, text: str):
    """Markdown bilan javob beradi; parse xatosida oddiy matnda qayta uriniladi.

    MUHIM: ilgari bitta buzuq belgi (masalan ism ichidagi "]") butun bloka xato
    berib, undan keyingi JAZO (ban/mute) bajarilmay qolardi.
    """
    try:
        return await message.reply_text(text, parse_mode='Markdown')
    except BadRequest as e:
        logger.warning(f"Markdown buzildi, oddiy matnda yuborilmoqda: {e}")
        try:
            return await message.reply_text(plain_text(text))
        except TelegramError as e2:
            logger.error(f"Javob yuborilmadi: {e2}")
            return None
    except TelegramError as e:
        logger.error(f"Javob yuborilmadi: {e}")
        return None


async def safe_send(bot, chat_id: int, text: str):
    """safe_reply ning send_message varianti."""
    try:
        return await bot.send_message(chat_id=chat_id, text=text, parse_mode='Markdown')
    except BadRequest as e:
        logger.warning(f"Markdown buzildi, oddiy matnda yuborilmoqda: {e}")
        try:
            return await bot.send_message(chat_id=chat_id, text=plain_text(text))
        except TelegramError as e2:
            logger.error(f"Xabar yuborilmadi: {e2}")
            return None
    except TelegramError as e:
        logger.error(f"Xabar yuborilmadi: {e}")
        return None


def _schedule_delete(context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int, delay: int) -> None:
    """Xabarni delay sekunddan keyin o'chirish. job_queue yo'q bo'lsa ham qulamaydi."""
    job_queue = getattr(context, 'job_queue', None)
    if job_queue is None:
        logger.warning("job_queue mavjud emas — xabar avtomatik o'chirilmaydi")
        return
    job_queue.run_once(delete_message_job, delay, data={'chat_id': chat_id, 'message_id': message_id})


async def delete_message_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    try:
        await context.bot.delete_message(chat_id=context.job.data['chat_id'], message_id=context.job.data['message_id'])
    except TelegramError:
        pass
