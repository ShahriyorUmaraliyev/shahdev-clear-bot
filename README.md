# ShahDev Clear Bot

Telegram guruhlarini spam va reklamadan tozalaydigan bot.

## Nima qiladi

- Link, domen (subdomenlar bilan) va reklama xabarlarini avtomatik o'chiradi
- **Matn ostiga yashirilgan havolani** ham ushlaydi ("Bu yerni bosing" → spam.com)
- **Komandalarni ham tekshiradi**: `/reklama http://spam.com` ham o'chiriladi
- 3 marta ogohlantirish: 2-da 10 daqiqa mute, 3-da ban
- Ogohlantirishlar **har guruh uchun alohida** va 30 kundan keyin o'z-o'zidan kuyadi
- Takroriy reklama yuborgan kanal guruhdan bloklanadi (`ban_chat_sender_chat`)
- Havolasiz spamni ham o'chiradi ("kuniga 500$ ishlang, lichkaga yozing") — o'zbek (lotin/kirill), rus va ingliz tillarida. Bunday xabar faqat o'chiriladi, jazo berilmaydi (`TEXT_SPAM_FILTER=false` bilan o'chiriladi)
- Yashirilgan havolani taniydi: `t . me/spam`, `spam[.]com`, `сайт.рф`
- 3 til: o'zbek, rus, ingliz. Guruh admini `/lang uz`, `/lang ru` yoki `/lang en` bilan tanlaydi
- Flood nazorati (har guruh uchun alohida hisoblanadi)
- Adminlar erkin yozadi (3 qatlamli tekshiruv: kesh → API → anonim admin)
- Admin panel: statistika, guruhlar, foydalanuvchilar, xabar tarqatish
- Bazaning har kunlik avtomatik nusxasi

Adminlar erkin yozishi uchun bot guruhda **admin** bo'lishi va
**Delete messages** + **Ban users** huquqlariga ega bo'lishi shart.

## O'rnatish

### Docker bilan (eng oson)

```bash
cp .env.example .env     # va .env ni to'ldiring
docker compose up -d --build
```

Baza va nusxalari `bot-data` nomli Docker volume'da saqlanadi.
Loglar: `docker compose logs -f`. To'xtatish: `docker compose down`
(`-v` qo'shmang — u bazani ham o'chiradi).

### Docker'siz

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env     # va .env ni to'ldiring
venv/bin/python main.py
```

`.env` ichidagi majburiy qiymatlar: `BOT_TOKEN`, `ADMIN_ID`, `BOT_USERNAME`
(username **"@" belgisiz**). Qolgan sozlamalar `.env.example` da izohlangan.

## Server (24/7)

To'liq qo'llanma: [DEPLOY-HETZNER.md](DEPLOY-HETZNER.md) — alohida Linux
foydalanuvchi, alohida venv, systemd xizmati.

Bot **faqat long-polling** rejimida ishlaydi: hech qanday port ochilmaydi,
tashqi web-server kerak emas.

## Tekshirish

```bash
venv/bin/python tests/selftest.py
venv/bin/python tests/test_spam_filter.py
```

Telegram'ga ulanmaydi: link aniqlash, flood nazorati, broadcast xato
mantig'i, baza va backup lokal tekshiriladi.

## Moderatsiya komandalari (guruhda, adminlar uchun)

| Komanda | Vazifasi |
|---|---|
| `/unwarn` | shu guruhdagi ogohlantirishlarni tozalash |
| `/unban` | banni olib tashlash |
| `/lang uz\|ru\|en` | guruhda bot tilini tanlash |
| `/unmute` | mute'ni olib tashlash (barcha huquqlar qaytariladi) |

Har biri xabarga **reply** qilib yoki `/unban <ID yoki @username>` shaklida ishlaydi.

## Bot egasi uchun (shaxsiy chatda)

| Komanda | Vazifasi |
|---|---|
| `/start` | panel va tugmalar |
| `/users` | foydalanuvchilar ro'yxati |
| `/activity [soat]` | moderatsiya jurnali (o'chirilgan spam/flood) |
| `/refreshadmins` | admin ro'yxatlarini qayta yuklash |
| `/cancel` | xabar tarqatishni bekor qilish |

## Kanal nomidan yuborilgan xabarlar

Telegram'da kanal yoki guruh nomidan yuborilgan xabarda haqiqiy yuboruvchi
ko'rsatilmaydi — o'rniga xizmat akkaunti turadi. Shuning uchun bunday
xabarlar alohida tekshiriladi va quyidagilar **o'chirilmaydi**:

- guruhning o'zi nomidan yozilgan xabar (anonim admin)
- guruhga bog'langan kanalning avtomatik forward qilingan posti
- bog'langan kanal nomidan yozilgan xabar
- `ALLOWED_CHANNELS` ro'yxatidagi kanallar

Boshqa kanal nomidan kelgan reklama o'chiriladi (kanalga ogohlantirish
berib bo'lmaydi, shuning uchun faqat xabar o'chadi).

## Moderatsiya qanday ishlaydi

Moderatsiya handleri `group=-1` da ro'yxatdan o'tadi — ya'ni barcha boshqa
handlerlardan **oldin** ishlaydi va komandalarni ham qamrab oladi. Xabar
o'chirilsa `ApplicationHandlerStop` ko'tariladi va qolgan handlerlar
o'chirilgan xabarga javob bermaydi.

Jazo (ban/mute) **ogohlantirish xabari yuborilishidan oldin** qo'llanadi —
shunday qilib xabar yuborishdagi har qanday xato jazoni bekor qilmaydi.
Foydalanuvchi ismi va guruh nomi `safe_md()` bilan tozalanadi: Markdown
orqali botning o'z xabariga havola joylash mumkin emas.

## Maxfiylik

Oddiy xabarlar bazaga **umuman yozilmaydi** — na matni, na yozuvi.
Jurnalga faqat moderatsiya hodisalari (o'chirilgan spam, flood) tushadi va
7 kundan keyin avtomatik o'chiriladi (`LOG_MESSAGE_TEXT=true` bilan barcha
xabar matnini yoqish mumkin).

## Kod tuzilishi

| Fayl | Vazifasi |
|---|---|
| `main.py` | botni ishga tushiradi |
| `clearbot/spam_filter.py` | havolasiz spam qoidalari |
| `clearbot/detect.py` | xabarda havola yoki reklama borligini aniqlash |
| `clearbot/texts.py` | uch tildagi matnlar |
| `clearbot/config.py` | `.env` sozlamalari |
| `clearbot/database.py` | SQLite bazasi |
| `clearbot/admins.py` | kim admin ekanini aniqlash |
| `clearbot/flood.py` | flood nazorati |
| `clearbot/channels.py` | kanal nomidan yozilgan xabarlar |
| `clearbot/state.py`, `clearbot/utils.py` | keshlar va yordamchi funksiyalar |
| `clearbot/handlers/` | buyruqlar, tugmalar va guruh xabarlariga javob |
| `clearbot/app.py` | hammasini yig'ib, botni sozlaydi |

## Litsenziya

[MIT](LICENSE)
