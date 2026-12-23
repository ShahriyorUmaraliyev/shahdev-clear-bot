"""Sozlamalar (.env), log va vaqt mintaqasi."""
import logging
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Tuple
from zoneinfo import ZoneInfo

from clearbot.texts import LANGUAGES

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger(__name__)

UZ_TZ = ZoneInfo('Asia/Tashkent')


# Faqat haqiqiy butun son: "-100123" ha, "--5" yoki "12a" yo'q
_INT_RE = re.compile(r'-?\d+')


def _env_bool(name: str, default: bool = False) -> bool:
    """ENV dan bool o'qish: 1/true/yes/on/ha -> True."""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ('1', 'true', 'yes', 'on', 'ha')


def _env_ids(name: str) -> set:
    """ENV dan vergul/bo'shliq bilan ajratilgan ID ro'yxatini o'qish.

    Faqat to'g'ri butun son qabul qilinadi. Ilgari "--5" kabi qiymat
    `lstrip('-').isdigit()` tekshiruvidan o'tib, int() da bot ishga tushmay qolardi.
    """
    out = set()
    for part in re.split(r'[,\s;]+', os.getenv(name, "") or ""):
        part = part.strip()
        if _INT_RE.fullmatch(part):
            out.add(int(part))
        elif part:
            logging.getLogger(__name__).warning(
                "%s ichidagi noto'g'ri qiymat e'tiborsiz qoldirildi: %r", name, part)
    return out


@dataclass
class Config:
    """Centralized bot configuration"""
    BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")
    ADMIN_ID: int = int(os.getenv("ADMIN_ID", "0") or "0")
    BOT_USERNAME: str = os.getenv("BOT_USERNAME", "")

    # Loyiha papkasi (main.py turgan joy): .env va baza shu yerda, clearbot/ ichida EMAS
    BASE_DIR: str = field(default_factory=lambda: os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    DB_FILE: str = field(init=False)
    BACKUP_DIR: str = field(init=False)
    ADMIN_IDS: frozenset = field(init=False)

    # Qo'shimcha adminlar: ADMIN_IDS=111,222 (ADMIN_ID asosiy — bildirishnomalar unga ketadi)
    # Bot o'chganda kelgan xabarlar tashlab yuborilsinmi (default: YO'Q, hammasi ko'rib chiqiladi)
    DROP_PENDING_UPDATES: bool = field(default_factory=lambda: _env_bool("DROP_PENDING_UPDATES", False))
    # Oddiy xabarlar matni bazaga yozilsinmi (default: YO'Q — maxfiylik.
    # Spam/flood xabarlari dalil sifatida har holda saqlanadi)
    LOG_MESSAGE_TEXT: bool = field(default_factory=lambda: _env_bool("LOG_MESSAGE_TEXT", False))
    # Har qanday @username reklama deb hisoblansinmi (default: YO'Q — oddiy tag jazolanmaydi)
    BLOCK_MENTIONS: bool = field(default_factory=lambda: _env_bool("BLOCK_MENTIONS", False))
    # Havolasiz spam ("kuniga 500$ ishlang, lichkaga yozing") o'chirilsinmi (default: HA).
    # Bunday xabar faqat o'chiriladi — ogohlantirish, mute va ban berilmaydi.
    TEXT_SPAM_FILTER: bool = field(default_factory=lambda: _env_bool("TEXT_SPAM_FILTER", True))
    # Guruh yoki foydalanuvchi tili noma'lum bo'lganda ishlatiladigan til: uz, ru, en
    DEFAULT_LANG: str = field(default_factory=lambda: os.getenv("DEFAULT_LANG", "uz").strip().lower())
    # "Yordam" bo'limidagi aloqa tugmasida ko'rinadigan ism
    OWNER_NAME: str = field(default_factory=lambda: os.getenv("OWNER_NAME", "").strip() or "Admin")
    # Nomidan erkin yozishi mumkin bo'lgan kanallar: ALLOWED_CHANNELS=@mening_kanalim,-1001234567890
    ALLOWED_CHANNEL_IDS: frozenset = field(init=False)
    ALLOWED_CHANNEL_USERNAMES: frozenset = field(init=False)

    MAX_WARNS: int = 3
    # Ogohlantirish shu kundan keyin o'z-o'zidan kuyib ketadi (har guruh uchun alohida)
    WARN_TTL_DAYS: int = 30
    MUTE_DURATION_MINUTES: int = 10
    FLOOD_LIMIT: int = 3
    FLOOD_WINDOW_SECONDS: int = 5
    WARNING_DELETE_DELAY: int = 10
    BROADCAST_DELAY: float = 0.3
    FLOOD_CLEANUP_MINUTES: int = 5

    DB_TIMEOUT: int = 10

    PM_FLOOD_LIMIT: int = 5
    # Bitta odamdan kuniga shuncha xabar adminga yo'naltiriladi, keyin to'xtaydi
    PM_DAILY_LIMIT: int = 30
    PM_FLOOD_WINDOW_SECONDS: int = 10
    ADMIN_REFRESH_DELAY: float = 0.4
    BACKUP_KEEP: int = 7

    LINK_PATTERNS: Tuple[re.Pattern, ...] = field(default_factory=tuple)

    def __post_init__(self):

        # DB_PATH env orqali persistent volume (Cloud Run/Docker) ga yo'naltirish mumkin.
        # Cloud Run'da lokal disk vaqtinchalik — baza yo'qolmasligi uchun volume ulang.
        self.DB_FILE = os.getenv("DB_PATH") or os.path.join(self.BASE_DIR, "bot_data.db")
        self.BACKUP_DIR = os.getenv("BACKUP_DIR") or os.path.join(self.BASE_DIR, "backups")

        # BOT_USERNAME oldidagi "@" ni olib tashlaymiz — aks holda
        # "https://t.me/@user?startgroup=true" havolasi buziladi
        self.BOT_USERNAME = (self.BOT_USERNAME or "").strip().lstrip('@')

        if self.DEFAULT_LANG not in LANGUAGES:
            logging.getLogger(__name__).warning(
                "DEFAULT_LANG noto'g'ri: %r — 'uz' ishlatiladi", self.DEFAULT_LANG)
            self.DEFAULT_LANG = 'uz'

        ids = _env_ids("ADMIN_IDS")
        if self.ADMIN_ID:
            ids.add(self.ADMIN_ID)
        elif ids:
            self.ADMIN_ID = sorted(ids)[0]
        self.ADMIN_IDS = frozenset(ids)

        chan_ids, chan_names = set(), set()
        for part in re.split(r'[,\s;]+', os.getenv("ALLOWED_CHANNELS", "") or ""):
            part = part.strip()
            if not part:
                continue
            if _INT_RE.fullmatch(part):
                chan_ids.add(int(part))
            else:
                chan_names.add(part.lstrip('@').lower())
        self.ALLOWED_CHANNEL_IDS = frozenset(chan_ids)
        self.ALLOWED_CHANNEL_USERNAMES = frozenset(chan_names)

        patterns = [
            r'http[s]?://(?:[a-zA-Z0-9]|[$-_@.&+]|[!*\\(\\),]|(?:%[0-9a-fA-F][0-9a-fA-F]))+',
            r'www\.[a-zA-Z0-9-]+\.[a-zA-Z]{2,}',
            r't\.me/[a-zA-Z0-9_+]+',
            r'(?:telegram\.me|telegram\.dog)/[a-zA-Z0-9_+]+',
            # DIQQAT: @mention bu yerda YO'Q. Oddiy "@ali" tagi reklama emas —
            # u contains_link() ichida reklama konteksti bilan birga tekshiriladi.
            # domen: SUBDOMENLAR BILAN. Ilgari "(?<!...)" nuqtadan keyingi qismni
            # tutmasdi va shop.spam.com, my.casino.com kabi havolalar o'tib ketardi.
            # Oxirgi bo'g'inda kamida bitta HARF bo'lishi shart — shunda "versiya 1.0.net"
            # yoki IP-ga o'xshash raqamlar domen deb hisoblanmaydi.
            r'(?<![a-zA-Z0-9@.-])(?:[a-zA-Z0-9][a-zA-Z0-9-]*\.)*[a-zA-Z0-9-]*[a-zA-Z][a-zA-Z0-9-]*\.(com|net|org|uz|ru|me|io|co|info|online|site|kg|tj|xyz|top|shop|store|link|club)\b',
            r'bit\.ly/[a-zA-Z0-9]+',
            r'tinyurl\.com/[a-zA-Z0-9]+',
        ]
        self.LINK_PATTERNS = tuple(re.compile(p, re.IGNORECASE) for p in patterns)

    def is_allowed_channel(self, sender_chat) -> bool:
        """Shu kanal nomidan yozishga ruxsat berilganmi (ALLOWED_CHANNELS)."""
        if sender_chat is None:
            return False
        if sender_chat.id in self.ALLOWED_CHANNEL_IDS:
            return True
        uname = (getattr(sender_chat, 'username', None) or '').lower()
        return bool(uname) and uname in self.ALLOWED_CHANNEL_USERNAMES

    def validate(self) -> bool:
        if not self.BOT_TOKEN:
            raise ValueError("BOT_TOKEN is required")
        if not self.ADMIN_ID:
            raise ValueError("ADMIN_ID is required (yoki ADMIN_IDS)")
        if not self.BOT_USERNAME:
            logger.warning("BOT_USERNAME bo'sh — \"Guruhga qo'shish\" tugmasi ishlamaydi")
        return True


config = Config()


def setup_logging() -> logging.Logger:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')

    log_format = '%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s'

    logging.basicConfig(
        format=log_format,
        level=logging.INFO,
        handlers=[
            logging.StreamHandler(sys.stdout)
        ]
    )

    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    logging.getLogger("telegram").setLevel(logging.WARNING)

    return logging.getLogger(__name__)


setup_logging()
