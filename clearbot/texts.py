"""Foydalanuvchiga ko'rinadigan matnlar: o'zbek, rus, ingliz.

Yangi til qo'shish: LANGUAGES ga kodini yozing va har bir kalitga tarjima
qo'shing. Tarjima yoki {o'zgaruvchi} tushib qolsa tests/selftest.py xato beradi.
"""
from typing import Optional

LANGUAGES = {'uz': "O'zbekcha", 'ru': 'Русский', 'en': 'English'}

TEXTS = {
    # ------------------------------------------------------------ moderatsiya
    'flood': {
        'uz': "⚠️ **{user}**\n\n🚫 Flooding taqiqlanadi! Iltimos, sekinroq yozing.",
        'ru': "⚠️ **{user}**\n\n🚫 Флуд запрещён! Пожалуйста, пишите медленнее.",
        'en': "⚠️ **{user}**\n\n🚫 No flooding! Please slow down.",
    },
    'text_spam': {
        'uz': "🚫 **{user}**, xabaringiz reklamaga o'xshagani uchun o'chirildi.\n\nXato bo'lsa, guruh adminiga murojaat qiling.",
        'ru': "🚫 **{user}**, ваше сообщение удалено: оно похоже на рекламу.\n\nЕсли это ошибка, обратитесь к администратору группы.",
        'en': "🚫 **{user}**, your message was removed because it looks like spam.\n\nIf this is a mistake, contact a group admin.",
    },
    'link_removed': {
        'uz': "⚠️ **{user}**\n\n🚫 Reklama o'chirildi!\n\n⚠️ Iltimos **\"{group}\"** guruhida reklama tarqatmang!",
        'ru': "⚠️ **{user}**\n\n🚫 Реклама удалена!\n\n⚠️ Пожалуйста, не рекламируйте в группе **\"{group}\"**!",
        'en': "⚠️ **{user}**\n\n🚫 Advertising removed!\n\n⚠️ Please do not advertise in **\"{group}\"**!",
    },
    'warning': {
        'uz': "{icon} **{user}**\n\n🚫 **{count}/{limit} OGOHLANTIRISH**{punishment}\n\n⚠️ Iltimos **\"{group}\"** guruhida reklama tarqatmang!",
        'ru': "{icon} **{user}**\n\n🚫 **ПРЕДУПРЕЖДЕНИЕ {count}/{limit}**{punishment}\n\n⚠️ Пожалуйста, не рекламируйте в группе **\"{group}\"**!",
        'en': "{icon} **{user}**\n\n🚫 **WARNING {count}/{limit}**{punishment}\n\n⚠️ Please do not advertise in **\"{group}\"**!",
    },
    'punish_ban': {'uz': " — BAN!", 'ru': " — БАН!", 'en': " — BANNED!"},
    'punish_ban_failed': {
        'uz': " (ban qilib bo'lmadi — bot huquqlarini tekshiring)",
        'ru': " (не удалось забанить — проверьте права бота)",
        'en': " (could not ban — check the bot's permissions)",
    },
    'punish_mute': {
        'uz': " — {minutes} daqiqa mute!", 'ru': " — мут на {minutes} мин.!", 'en': " — muted for {minutes} minutes!",
    },
    'punish_mute_failed': {
        'uz': " (mute qilib bo'lmadi — bot huquqlarini tekshiring)",
        'ru': " (не удалось замутить — проверьте права бота)",
        'en': " (could not mute — check the bot's permissions)",
    },
    'channel_spam': {
        'uz': "🚫 **{name}** kanali nomidan yuborilgan reklama o'chirildi.",
        'ru': "🚫 Удалена реклама от имени канала **{name}**.",
        'en': "🚫 Removed advertising sent on behalf of the channel **{name}**.",
    },
    'channel_banned': {
        'uz': "\n\n⛔️ Takroriy reklama uchun kanal guruhdan bloklandi.",
        'ru': "\n\n⛔️ Канал заблокирован в группе за повторную рекламу.",
        'en': "\n\n⛔️ The channel was banned from the group for repeated advertising.",
    },
    # ------------------------------------------------------------ guruh
    'welcome_member': {
        'uz': "👋 Xush kelibsiz, **{user}**!\n\n⚠️ Iltimos **\"{group}\"** guruhida reklama tarqatmang!\n\n🛡 Bu guruh spam va reklamadan himoyalangan.",
        'ru': "👋 Добро пожаловать, **{user}**!\n\n⚠️ Пожалуйста, не рекламируйте в группе **\"{group}\"**!\n\n🛡 Эта группа защищена от спама и рекламы.",
        'en': "👋 Welcome, **{user}**!\n\n⚠️ Please do not advertise in **\"{group}\"**!\n\n🛡 This group is protected from spam and advertising.",
    },
    'setup_ok': {
        'uz': "✅ **Bot muvaffaqiyatli faollashtirildi!**\n\n🛡 Guruhingiz endi spam va reklamadan himoyalangan.\n\n**Bot qanday ishlaydi:**\n• Link va reklama avtomatik o'chiriladi\n• {limit} marta ogohlantirish → ban\n• Ogohlantirish {days} kundan keyin kuyadi\n• Adminlar erkin yoza oladi\n\n🌐 Til: `/lang uz` · `/lang ru` · `/lang en`",
        'ru': "✅ **Бот успешно активирован!**\n\n🛡 Ваша группа теперь защищена от спама и рекламы.\n\n**Как работает бот:**\n• Ссылки и реклама удаляются автоматически\n• {limit} предупреждения → бан\n• Предупреждение сгорает через {days} дней\n• Администраторы пишут свободно\n\n🌐 Язык: `/lang uz` · `/lang ru` · `/lang en`",
        'en': "✅ **The bot is active!**\n\n🛡 Your group is now protected from spam and advertising.\n\n**How it works:**\n• Links and ads are removed automatically\n• {limit} warnings → ban\n• A warning expires after {days} days\n• Admins can post freely\n\n🌐 Language: `/lang uz` · `/lang ru` · `/lang en`",
    },
    'setup_rights': {
        'uz': "⚠️ **Bot admin huquqlari to'liq emas!**\n\nGuruh to'liq ishlashi uchun botga quyidagi huquqlarni bering:\n\n✅ **Delete messages**\n✅ **Ban users**\n✅ **Restrict members**",
        'ru': "⚠️ **У бота не хватает прав администратора!**\n\nДля полноценной работы дайте боту права:\n\n✅ **Delete messages** (удаление сообщений)\n✅ **Ban users** (блокировка)\n✅ **Restrict members** (ограничение)",
        'en': "⚠️ **The bot is missing admin rights!**\n\nPlease grant the bot these permissions:\n\n✅ **Delete messages**\n✅ **Ban users**\n✅ **Restrict members**",
    },
    'setup_not_admin': {
        'uz': "❌ **Bot admin emas!**\n\n⚠️ **MUHIM:** Guruh to'liq ishlashi uchun botni **ADMIN** qiling!",
        'ru': "❌ **Бот не администратор!**\n\n⚠️ **ВАЖНО:** сделайте бота **АДМИНИСТРАТОРОМ**, иначе он не сможет работать!",
        'en': "❌ **The bot is not an admin!**\n\n⚠️ **IMPORTANT:** make the bot an **ADMIN**, otherwise it cannot work!",
    },
    'group_start': {
        'uz': "✅ Bot faol ishlayapti!\n🛡 Guruh spam va reklamadan himoyalangan.",
        'ru': "✅ Бот работает!\n🛡 Группа защищена от спама и рекламы.",
        'en': "✅ The bot is running!\n🛡 This group is protected from spam and advertising.",
    },
    # ------------------------------------------------------------ admin komandalari
    'admins_only': {
        'uz': "❌ Bu komanda faqat adminlar uchun.",
        'ru': "❌ Эта команда только для администраторов.",
        'en': "❌ This command is for admins only.",
    },
    'usage': {
        'uz': "ℹ️ Foydalanish: xabarga **reply** qilib `/{command}` yoki `/{command} <ID|@username>`",
        'ru': "ℹ️ Использование: ответьте на сообщение командой `/{command}` или `/{command} <ID|@username>`",
        'en': "ℹ️ Usage: **reply** to a message with `/{command}` or send `/{command} <ID|@username>`",
    },
    'unwarned': {
        'uz': "✅ {user} — bu guruhdagi ogohlantirishlari tozalandi.",
        'ru': "✅ {user} — предупреждения в этой группе сняты.",
        'en': "✅ {user} — warnings in this group were cleared.",
    },
    'unbanned': {
        'uz': "✅ {user} — bani olib tashlandi.", 'ru': "✅ {user} — разбанен.", 'en': "✅ {user} — unbanned.",
    },
    'unban_failed': {
        'uz': "❌ {user} — Telegram banni olmadi: `{error}`",
        'ru': "❌ {user} — Telegram не снял бан: `{error}`",
        'en': "❌ {user} — Telegram did not lift the ban: `{error}`",
    },
    'unmuted': {
        'uz': "✅ {user} — mute olib tashlandi.", 'ru': "✅ {user} — мут снят.", 'en': "✅ {user} — unmuted.",
    },
    'unmute_failed': {
        'uz': "❌ Mute'ni ololmadim (bot huquqlarini tekshiring).",
        'ru': "❌ Не удалось снять мут (проверьте права бота).",
        'en': "❌ Could not unmute (check the bot's permissions).",
    },
    'lang_usage': {
        'uz': "🌐 Guruh tili: **{current}**\n\nO'zgartirish: `/lang uz` · `/lang ru` · `/lang en`",
        'ru': "🌐 Язык группы: **{current}**\n\nИзменить: `/lang uz` · `/lang ru` · `/lang en`",
        'en': "🌐 Group language: **{current}**\n\nChange it: `/lang uz` · `/lang ru` · `/lang en`",
    },
    'lang_set': {
        'uz': "✅ Guruh tili: **{current}**", 'ru': "✅ Язык группы: **{current}**", 'en': "✅ Group language: **{current}**",
    },
    'lang_failed': {
        'uz': "❌ Tilni saqlab bo'lmadi, keyinroq urinib ko'ring.",
        'ru': "❌ Не удалось сохранить язык, попробуйте позже.",
        'en': "❌ Could not save the language, please try again later.",
    },
    # ------------------------------------------------------------ shaxsiy chat
    'new_user': {
        'uz': "🎉 **TABRIKLAYMIZ, {name}!**\n\n🎊 Siz botimizning yangi foydalanuvchisisiz!\n\n✨ Botdan foydalanganingiz uchun tashakkur!\n🛡 Endi guruhlaringizni himoya qilishingiz mumkin.",
        'ru': "🎉 **ПОЗДРАВЛЯЕМ, {name}!**\n\n🎊 Вы новый пользователь бота!\n\n✨ Спасибо, что выбрали нас!\n🛡 Теперь вы можете защитить свои группы.",
        'en': "🎉 **WELCOME, {name}!**\n\n🎊 You are a new user of the bot!\n\n✨ Thank you for using it!\n🛡 You can now protect your groups.",
    },
    'welcome': {
        'uz': "👋 Assalomu alaykum, **{name}**!\n\n🛡 Men guruhlarni spam va reklamadan himoya qiluvchi botman.\n\n**Imkoniyatlar:**\n• 🔗 Link va reklama bloklash\n• ⚠️ Avtomatik ogohlantirish\n• 🔇 Spam nazorati",
        'ru': "👋 Здравствуйте, **{name}**!\n\n🛡 Я защищаю группы от спама и рекламы.\n\n**Возможности:**\n• 🔗 Блокировка ссылок и рекламы\n• ⚠️ Автоматические предупреждения\n• 🔇 Контроль спама",
        'en': "👋 Hello, **{name}**!\n\n🛡 I protect groups from spam and advertising.\n\n**Features:**\n• 🔗 Link and ad blocking\n• ⚠️ Automatic warnings\n• 🔇 Spam control",
    },
    'help': {
        'uz': "📞 ALOQA\n\nBotda muammo yuzaga kelsa, quyidagi tugmani bosing:",
        'ru': "📞 КОНТАКТЫ\n\nЕсли с ботом возникла проблема, нажмите кнопку ниже:",
        'en': "📞 CONTACT\n\nIf something is wrong with the bot, press the button below:",
    },
    'btn_add': {'uz': "➕ Guruhga qo'shish", 'ru': "➕ Добавить в группу", 'en': "➕ Add to a group"},
    'btn_help': {'uz': "ℹ️ Yordam", 'ru': "ℹ️ Помощь", 'en': "ℹ️ Help"},
    'btn_back': {'uz': "🔙 Orqaga", 'ru': "🔙 Назад", 'en': "🔙 Back"},
    'pm_flood': {
        'uz': "⏳ Juda tez yozyapsiz. Iltimos sekinroq — aks holda xabarlaringiz yetib bormaydi.",
        'ru': "⏳ Вы пишете слишком быстро. Помедленнее, иначе сообщения не дойдут.",
        'en': "⏳ You are writing too fast. Please slow down or your messages will not be delivered.",
    },
    'pm_limit': {
        'uz': "ℹ️ Bugunlik xabar chegarasiga yetdingiz. Ertaga davom etamiz.",
        'ru': "ℹ️ Вы достигли дневного лимита сообщений. Продолжим завтра.",
        'en': "ℹ️ You have reached today's message limit. Let's continue tomorrow.",
    },
}


def pick_language(code: Optional[str], default: str) -> str:
    """Telegram til kodini ("ru-RU") botdagi tilga moslaydi. Kod yo'q bo'lsa — default."""
    if not code:
        return default
    short = code.lower().split('-')[0]
    return short if short in LANGUAGES else 'en'


def t(lang: str, key: str, **values) -> str:
    variants = TEXTS[key]
    return variants.get(lang, variants['en']).format(**values)
