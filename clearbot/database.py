"""SQLite bazasi: foydalanuvchilar, guruhlar, ogohlantirishlar, jurnal."""
import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Optional

import aiosqlite

from clearbot.config import config
from clearbot.utils import get_uz_time

logger = logging.getLogger(__name__)


class Database:
    """Async database manager (Simple SQLite)"""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_lock = asyncio.Lock()
        self._conn = None
        self._conn_lock = asyncio.Lock()

    async def _connect(self):
        conn = await aiosqlite.connect(self.db_path, timeout=config.DB_TIMEOUT)
        conn.row_factory = aiosqlite.Row
        await conn.execute('PRAGMA journal_mode=WAL')
        await conn.execute('PRAGMA synchronous=NORMAL')
        await conn.execute(f'PRAGMA busy_timeout={config.DB_TIMEOUT * 1000}')
        return conn

    @asynccontextmanager
    async def get_connection(self):
        """BITTA doimiy ulanishni qayta ishlatadi.

        Ilgari har bir amal uchun yangi ulanish ochilardi (bitta guruh xabariga ~4 ta).
        Ko'p guruhda bu "database is locked" xatolarini keltirib chiqaradi.
        Lock ketma-ketlikni ta'minlaydi — SQLite baribir yozishni navbatga qo'yadi.
        DIQQAT: lock qayta kirmaydigan (non-reentrant) — get_connection ichida
        yana get_connection chaqirmang.
        """
        async with self._conn_lock:
            if self._conn is None:
                self._conn = await self._connect()
            try:
                yield self._conn
            except Exception:
                try:
                    await self._conn.rollback()
                except Exception:
                    # Ulanish buzilgan — yopib tashlaymiz, keyingi amalda qaytadan ochiladi
                    try:
                        await self._conn.close()
                    except Exception:
                        pass
                    self._conn = None
                raise

    async def close(self) -> None:
        async with self._conn_lock:
            if self._conn is not None:
                try:
                    await self._conn.close()
                    logger.info("Baza ulanishi yopildi")
                except Exception as e:
                    logger.warning(f"Baza ulanishini yopishda xato: {e}")
                self._conn = None

    async def backup(self, only_if_older_than: Optional[int] = None) -> Optional[str]:
        """Bazaning nusxasini oladi (VACUUM INTO — bot ishlab turganda ham xavfsiz).

        Oxirgi config.BACKUP_KEEP ta nusxa saqlanadi, qolganlari o'chiriladi.
        only_if_older_than berilsa va oxirgi nusxa shundan yangi bo'lsa — hech narsa
        qilmaydi. Bu bot bir necha marta qayta ishga tushganda kunlik nusxalarning
        yangi fayllar bilan siqib chiqarilishini oldini oladi.
        """
        try:
            os.makedirs(config.BACKUP_DIR, exist_ok=True)

            if only_if_older_than is not None:
                existing = [os.path.join(config.BACKUP_DIR, f)
                            for f in os.listdir(config.BACKUP_DIR)
                            if f.startswith('bot_data-') and f.endswith('.db')]
                if existing:
                    newest = max(os.path.getmtime(p) for p in existing)
                    if time.time() - newest < only_if_older_than:
                        logger.info("Backup o'tkazib yuborildi — yaqinda nusxa olingan")
                        return None
            stamp = get_uz_time().strftime('%Y%m%d-%H%M%S-%f')
            dest = os.path.join(config.BACKUP_DIR, f'bot_data-{stamp}.db')
            if os.path.exists(dest):
                os.remove(dest)

            # VACUUM tranzaksiya ichida ishlamaydi — alohida autocommit ulanish
            async with aiosqlite.connect(self.db_path, timeout=config.DB_TIMEOUT,
                                         isolation_level=None) as conn:
                await conn.execute('VACUUM INTO ?', (dest,))

            files = sorted(f for f in os.listdir(config.BACKUP_DIR)
                           if f.startswith('bot_data-') and f.endswith('.db'))
            for old in (files[:-config.BACKUP_KEEP] if len(files) > config.BACKUP_KEEP else []):
                try:
                    os.remove(os.path.join(config.BACKUP_DIR, old))
                except OSError as e:
                    logger.warning(f"Eski backup o'chmadi ({old}): {e}")

            size_kb = os.path.getsize(dest) // 1024
            logger.info(f"Backup olindi: {dest} ({size_kb} KB)")
            return dest
        except Exception as e:
            logger.error(f"Backup olinmadi: {e}")
            return None

    async def init(self) -> None:
        async with self._init_lock:
            try:
                async with self.get_connection() as conn:
                    await conn.execute('''
                        CREATE TABLE IF NOT EXISTS users (
                            user_id INTEGER PRIMARY KEY,
                            username TEXT,
                            first_name TEXT,
                            message_count INTEGER DEFAULT 0,
                            warn_count INTEGER DEFAULT 0,
                            is_banned INTEGER DEFAULT 0,
                            started_bot INTEGER DEFAULT 0,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                    ''')
                    await conn.execute('CREATE INDEX IF NOT EXISTS idx_username ON users(username)')
                    await conn.execute('CREATE INDEX IF NOT EXISTS idx_banned ON users(is_banned)')

                    # Migratsiya: eski bazalarga started_bot ustunini qo'shamiz.
                    # Faqat botni shaxsiy chatda /start qilgan userlargagina broadcast yuboriladi
                    # (Telegram botga birinchi yozmagan userga xabar yuborishni taqiqlaydi).
                    existing_cols = await (await conn.execute("PRAGMA table_info(users)")).fetchall()
                    if 'started_bot' not in {col[1] for col in existing_cols}:
                        await conn.execute('ALTER TABLE users ADD COLUMN started_bot INTEGER DEFAULT 0')
                    await conn.execute('CREATE INDEX IF NOT EXISTS idx_started ON users(started_bot)')

                    await conn.execute('''
                        CREATE TABLE IF NOT EXISTS groups (
                            chat_id INTEGER PRIMARY KEY,
                            title TEXT NOT NULL,
                            is_active INTEGER DEFAULT 1,
                            member_count INTEGER DEFAULT 0,
                            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                    ''')
                    # Migratsiya: guruh tili (NULL = tanlanmagan, DEFAULT_LANG ishlatiladi)
                    group_cols = await (await conn.execute("PRAGMA table_info(groups)")).fetchall()
                    if 'lang' not in {col[1] for col in group_cols}:
                        await conn.execute('ALTER TABLE groups ADD COLUMN lang TEXT')
                    await conn.execute('CREATE INDEX IF NOT EXISTS idx_active_groups ON groups(is_active)')

                    await conn.execute('''
                        CREATE TABLE IF NOT EXISTS activity_log (
                            id INTEGER PRIMARY KEY AUTOINCREMENT,
                            user_id INTEGER NOT NULL,
                            username TEXT,
                            first_name TEXT,
                            chat_id INTEGER NOT NULL,
                            chat_title TEXT,
                            message_text TEXT,
                            message_type TEXT,
                            action_taken TEXT,
                            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                    ''')
                    await conn.execute('CREATE INDEX IF NOT EXISTS idx_activity_timestamp ON activity_log(timestamp)')
                    await conn.execute('CREATE INDEX IF NOT EXISTS idx_activity_chat ON activity_log(chat_id)')
                    await conn.execute('CREATE INDEX IF NOT EXISTS idx_activity_user ON activity_log(user_id)')

                    await conn.execute('''
                        CREATE TABLE IF NOT EXISTS stats (
                            key TEXT PRIMARY KEY,
                            value INTEGER DEFAULT 0,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                        )
                    ''')

                    # Ogohlantirishlar HAR GURUH uchun alohida saqlanadi.
                    # Ilgari users.warn_count umumiy edi: 3 xil guruhda bittadan
                    # ogohlantirish olgan odam ban bo'lardi.
                    await conn.execute('''
                        CREATE TABLE IF NOT EXISTS chat_warnings (
                            chat_id INTEGER NOT NULL,
                            user_id INTEGER NOT NULL,
                            count INTEGER NOT NULL DEFAULT 0,
                            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                            PRIMARY KEY (chat_id, user_id)
                        )
                    ''')
                    await conn.execute('CREATE INDEX IF NOT EXISTS idx_warn_updated ON chat_warnings(updated_at)')

                    stats_keys = ['total_messages', 'blocked_links', 'banned_users', 'muted_users', 'total_warnings', 'broadcasts_sent']
                    for key in stats_keys:
                        await conn.execute('INSERT OR IGNORE INTO stats (key, value) VALUES (?, 0)', (key,))

                    await conn.commit()
            except Exception as e:
                logger.exception(f"Database initialization failed: {e}")
                raise

    async def update_user(self, user_id: int, username: str, first_name: str,
                          count_message: bool = True, bump_total: bool = False) -> None:
        """Foydalanuvchini bazaga yozadi.

        count_message=False — faqat ism/username yangilanadi (guruhga kirish kabi
        hodisalarda xabar soni bekorga ko'paymasligi uchun).
        bump_total=True — faqat GURUH xabarlari umumiy hisobga qo'shiladi
        (ilgari shaxsiy xabarlar va guruhga kirishlar ham sanalardi).
        """
        try:
            inc = 1 if count_message else 0
            async with self.get_connection() as conn:
                await conn.execute('''
                    INSERT INTO users (user_id, username, first_name, message_count, warn_count)
                    VALUES (?, ?, ?, ?, 0)
                    ON CONFLICT(user_id) DO UPDATE SET
                        username = excluded.username,
                        first_name = excluded.first_name,
                        message_count = users.message_count + ?,
                        updated_at = CURRENT_TIMESTAMP
                ''', (user_id, username, first_name, inc, inc))
                if bump_total:
                    await conn.execute('UPDATE stats SET value = value + 1, updated_at = CURRENT_TIMESTAMP WHERE key = ?', ('total_messages',))
                await conn.commit()
        except Exception as e:
            logger.error(f"Error updating user {user_id}: {e}")

    async def update_group(self, chat_id: int, title: str, member_count: Optional[int] = None) -> None:
        try:
            async with self.get_connection() as conn:
                # member_count=None bo'lsa mavjud qiymat saqlanadi (COALESCE), aks holda yangilanadi
                await conn.execute('''
                    INSERT INTO groups (chat_id, title, is_active, member_count)
                    VALUES (?, ?, 1, COALESCE(?, 0))
                    ON CONFLICT(chat_id) DO UPDATE SET
                        title = excluded.title,
                        is_active = 1,
                        member_count = COALESCE(?, groups.member_count),
                        updated_at = CURRENT_TIMESTAMP
                ''', (chat_id, title, member_count, member_count))
                await conn.commit()
        except Exception as e:
            logger.error(f"Error updating group {chat_id}: {e}")

    async def get_group_lang(self, chat_id: int) -> Optional[str]:
        """Guruh uchun tanlangan til. Tanlanmagan bo'lsa None. Baza xatosi yuqoriga uzatiladi."""
        async with self.get_connection() as conn:
            row = await (await conn.execute(
                'SELECT lang FROM groups WHERE chat_id = ?', (chat_id,))).fetchone()
        return row['lang'] if row else None

    async def set_group_lang(self, chat_id: int, title: str, lang: str) -> bool:
        try:
            async with self.get_connection() as conn:
                await conn.execute('''
                    INSERT INTO groups (chat_id, title, lang) VALUES (?, ?, ?)
                    ON CONFLICT(chat_id) DO UPDATE SET lang = excluded.lang
                ''', (chat_id, title, lang))
                await conn.commit()
            return True
        except Exception as e:
            logger.error(f"Guruh tili saqlanmadi ({chat_id}): {e}")
            return False

    async def deactivate_group(self, chat_id: int) -> None:
        try:
            async with self.get_connection() as conn:
                await conn.execute('UPDATE groups SET is_active = 0, updated_at = CURRENT_TIMESTAMP WHERE chat_id = ?', (chat_id,))
                await conn.commit()
                logger.info(f"Guruh faolsizlantirildi: {chat_id}")
        except Exception as e:
            logger.error(f"deactivate_group({chat_id}) xatosi: {e}")

    async def increment_stat(self, key: str, amount: int = 1) -> None:
        try:
            async with self.get_connection() as conn:
                await conn.execute('UPDATE stats SET value = value + ?, updated_at = CURRENT_TIMESTAMP WHERE key = ?', (amount, key))
                await conn.commit()
        except Exception as e:
            logger.error(f"increment_stat({key}) xatosi: {e}")

    async def get_active_groups(self):
        try:
            async with self.get_connection() as conn:
                cursor = await conn.execute('SELECT chat_id, title FROM groups WHERE is_active = 1 ORDER BY title')
                rows = await cursor.fetchall()
                return [(row['chat_id'], row['title']) for row in rows]
        except Exception as e:
            logger.error(f"get_active_groups xatosi: {e}")
            return []

    async def get_all_users(self):
        # OPT-IN ro'yxat: faqat botni shaxsiy chatda OCHGAN (started_bot = 1) odamlar.
        # Guruhda yozib qolgan, lekin botni ochmagan odamlarga broadcast YUBORILMAYDI —
        # bu Telegram'ning so'ralmagan-xabar taqiqiga mos va botni ban xavfidan saqlaydi.
        # started_bot: 1 = obunachi (DM ochgan),  0 = guruh a'zosi (nishon emas),
        #             -1 = bloklagan (broadcast'da Forbidden bo'lgan, ro'yxatdan chiqarilgan).
        try:
            async with self.get_connection() as conn:
                cursor = await conn.execute('SELECT user_id, username, first_name FROM users WHERE is_banned = 0 AND started_bot = 1 ORDER BY user_id')
                rows = await cursor.fetchall()
                return [(row['user_id'], row['username'], row['first_name']) for row in rows]
        except Exception as e:
            logger.error(f"get_all_users xatosi: {e}")
            return []

    async def set_reachable(self, user_id: int, reachable: bool) -> None:
        """Broadcast natijasiga ko'ra userni 'yetadi' (1) yoki 'o'lik' (-1) deb belgilaydi."""
        try:
            async with self.get_connection() as conn:
                await conn.execute(
                    'UPDATE users SET started_bot = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?',
                    (1 if reachable else -1, user_id)
                )
                await conn.commit()
        except Exception as e:
            logger.error(f"set_reachable({user_id}) xatosi: {e}")

    async def mark_user_started(self, user_id: int, username: str, first_name: str) -> None:
        """Foydalanuvchi botni shaxsiy chatda ochganini belgilaydi (broadcast uchun yetib boradigan)."""
        try:
            async with self.get_connection() as conn:
                await conn.execute('''
                    INSERT INTO users (user_id, username, first_name, message_count, warn_count, started_bot)
                    VALUES (?, ?, ?, 0, 0, 1)
                    ON CONFLICT(user_id) DO UPDATE SET
                        started_bot = 1,
                        username = excluded.username,
                        first_name = excluded.first_name,
                        updated_at = CURRENT_TIMESTAMP
                ''', (user_id, username, first_name))
                await conn.commit()
        except Exception as e:
            logger.error(f"Error marking user {user_id} started: {e}")

    async def add_warning(self, chat_id: int, user_id: int, username: str, first_name: str) -> int:
        """Shu GURUHDAGI ogohlantirishlar sonini bittaga oshiradi va yangisini qaytaradi.

        Oxirgi ogohlantirish WARN_TTL_DAYS kundan eski bo'lsa — hisob 1 dan boshlanadi
        (eski gunoh abadiy yopishib qolmaydi). Xato bo'lsa 0 qaytaradi; chaqiruvchi
        0 da JAZO QO'LLAMAYDI.
        """
        try:
            async with self.get_connection() as conn:
                cursor = await conn.execute('''
                    INSERT INTO chat_warnings (chat_id, user_id, count)
                    VALUES (?, ?, 1)
                    ON CONFLICT(chat_id, user_id) DO UPDATE SET
                        count = CASE
                            WHEN chat_warnings.updated_at < datetime('now', ?) THEN 1
                            ELSE chat_warnings.count + 1
                        END,
                        updated_at = CURRENT_TIMESTAMP
                    RETURNING count
                ''', (chat_id, user_id, f'-{config.WARN_TTL_DAYS} days'))
                row = await cursor.fetchone()
                warn_count = row['count'] if row else 0

                # users.warn_count — umrbod umumiy hisob (faqat ko'rsatish uchun)
                await conn.execute('''
                    INSERT INTO users (user_id, username, first_name, message_count, warn_count)
                    VALUES (?, ?, ?, 0, 1)
                    ON CONFLICT(user_id) DO UPDATE SET
                        warn_count = users.warn_count + 1,
                        username = excluded.username,
                        first_name = excluded.first_name,
                        updated_at = CURRENT_TIMESTAMP
                ''', (user_id, username, first_name))
                await conn.execute('UPDATE stats SET value = value + 1, updated_at = CURRENT_TIMESTAMP WHERE key = ?', ('total_warnings',))
                await conn.commit()
                return warn_count
        except Exception as e:
            logger.error(f"Error adding warning for user {user_id} in chat {chat_id}: {e}")
            return 0

    async def get_warnings(self, chat_id: int, user_id: int) -> int:
        """Shu guruhdagi joriy ogohlantirishlar soni (muddati o'tganlari 0)."""
        try:
            async with self.get_connection() as conn:
                row = await (await conn.execute(
                    "SELECT count FROM chat_warnings WHERE chat_id = ? AND user_id = ? "
                    "AND updated_at >= datetime('now', ?)",
                    (chat_id, user_id, f'-{config.WARN_TTL_DAYS} days'))).fetchone()
                return row['count'] if row else 0
        except Exception as e:
            logger.error(f"get_warnings xatosi: {e}")
            return 0

    async def cleanup_old_warnings(self) -> int:
        """Muddati o'tgan ogohlantirish yozuvlarini o'chiradi."""
        try:
            async with self.get_connection() as conn:
                cursor = await conn.execute(
                    "DELETE FROM chat_warnings WHERE updated_at < datetime('now', ?)",
                    (f'-{config.WARN_TTL_DAYS} days',))
                deleted = cursor.rowcount
                await conn.commit()
                return deleted
        except Exception as e:
            logger.error(f"cleanup_old_warnings xatosi: {e}")
            return 0

    async def ban_user(self, user_id: int) -> None:
        try:
            async with self.get_connection() as conn:
                await conn.execute('UPDATE users SET is_banned = 1, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?', (user_id,))
                await conn.commit()
        except Exception as e:
            logger.error(f"ban_user({user_id}) xatosi: {e}")

    async def unban_user(self, user_id: int) -> None:
        try:
            async with self.get_connection() as conn:
                await conn.execute('UPDATE users SET is_banned = 0, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?', (user_id,))
                await conn.commit()
        except Exception as e:
            logger.error(f"unban_user({user_id}) xatosi: {e}")

    async def reset_warnings(self, user_id: int, chat_id: Optional[int] = None) -> None:
        """Ogohlantirishlarni tozalaydi. chat_id berilsa faqat o'sha guruhda."""
        try:
            async with self.get_connection() as conn:
                if chat_id is None:
                    await conn.execute('DELETE FROM chat_warnings WHERE user_id = ?', (user_id,))
                else:
                    await conn.execute('DELETE FROM chat_warnings WHERE chat_id = ? AND user_id = ?',
                                       (chat_id, user_id))
                await conn.execute('UPDATE users SET warn_count = 0, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?', (user_id,))
                await conn.commit()
        except Exception as e:
            logger.error(f"reset_warnings({user_id}) xatosi: {e}")

    async def get_stats(self):
        try:
            async with self.get_connection() as conn:
                cursor = await conn.execute('SELECT COUNT(*) as count FROM users')
                users_count = (await cursor.fetchone())['count']

                # Obunachi = botni shaxsiy chatda ochgan (broadcast yetib boradigan).
                # Ilgari panelda faqat "jami" ko'rsatilardi va u chalg'ituvchi edi.
                cursor = await conn.execute('SELECT COUNT(*) as count FROM users WHERE started_bot = 1')
                subs_count = (await cursor.fetchone())['count']

                cursor = await conn.execute('SELECT COUNT(*) as count FROM groups WHERE is_active = 1')
                groups_count = (await cursor.fetchone())['count']

                cursor = await conn.execute('SELECT key, value FROM stats')
                stats_rows = await cursor.fetchall()
                stats = {row['key']: row['value'] for row in stats_rows}

                return {'users': users_count, 'subscribers': subs_count,
                        'groups': groups_count, **stats}
        except Exception as e:
            logger.error(f"get_stats xatosi: {e}")
            return {'users': 0, 'subscribers': 0, 'groups': 0, 'blocked_links': 0, 'banned_users': 0, 'total_messages': 0, 'muted_users': 0, 'total_warnings': 0, 'broadcasts_sent': 0}

    async def log_activity(self, user_id, username, first_name, chat_id, chat_title, message_text, message_type, action_taken):
        try:
            # Maxfiylik: oddiy xabarlar matni SAQLANMAYDI.
            # Faqat spam/flood xabarlari dalil sifatida yoziladi
            # (LOG_MESSAGE_TEXT=true bo'lsa hammasi yoziladi).
            keep_text = config.LOG_MESSAGE_TEXT or message_type in ('spam_link', 'spam_text', 'flood')
            truncated_text = (message_text or "")[:500] if keep_text else ""
            async with self.get_connection() as conn:
                await conn.execute('''
                    INSERT INTO activity_log
                    (user_id, username, first_name, chat_id, chat_title, message_text, message_type, action_taken)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', (user_id, username, first_name, chat_id, chat_title, truncated_text, message_type, action_taken))
                await conn.commit()
        except Exception as e:
            logger.error(f"log_activity xatosi: {e}")

    async def get_stat(self, key: str, default: int = 0) -> int:
        try:
            async with self.get_connection() as conn:
                row = await (await conn.execute('SELECT value FROM stats WHERE key = ?', (key,))).fetchone()
                return row['value'] if row else default
        except Exception as e:
            logger.error(f"get_stat({key}) xatosi: {e}")
            return default

    async def set_stat(self, key: str, value: int) -> None:
        try:
            async with self.get_connection() as conn:
                await conn.execute('''
                    INSERT INTO stats (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP
                ''', (key, value))
                await conn.commit()
        except Exception as e:
            logger.error(f"set_stat({key}) xatosi: {e}")

    async def get_recent_activity(self, hours: int = 1, limit: int = 50):
        try:
            async with self.get_connection() as conn:
                cursor = await conn.execute('''
                    SELECT * FROM activity_log
                    WHERE timestamp > datetime('now', ? || ' hours')
                    ORDER BY timestamp DESC
                    LIMIT ?
                ''', (f'-{hours}', limit))
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"get_recent_activity xatosi: {e}")
            return []

    async def cleanup_old_activity(self, days: int = 7) -> int:
        try:
            async with self.get_connection() as conn:
                cursor = await conn.execute('''
                    DELETE FROM activity_log
                    WHERE timestamp < datetime('now', ? || ' days')
                ''', (f'-{days}',))
                deleted = cursor.rowcount
                await conn.commit()
                return deleted
        except Exception as e:
            logger.error(f"cleanup_old_activity xatosi: {e}")
            return 0


db = Database(config.DB_FILE)
