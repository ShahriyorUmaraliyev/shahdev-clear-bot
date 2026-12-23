"""Matnli spam filtri testlari. Ishga tushirish: python tests/test_spam_filter.py"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from clearbot.spam_filter import check_text, has_hidden_link  # noqa: E402

SPAM = [
    "Kuniga 500$ ishlang, lichkaga yozing",
    "Работа на дому, 300$ в день, пиши в лс",
    "Earn $500 daily, DM me now",
    "Crypto signals 100% profit write me",
    "Uyda o'tirib pul ishlashni xohlaysizmi? Shaxsiyga yozing",
    "Uyda oʻtirib daromad qiling, tajriba shart emas, lichkaga yozing",
    "Уйда ўтириб пул ишланг, личкага ёзинг",
    "Кунига 200$ даромад, шахсийга ёзинг",
    "Kazino bonus 100%, hoziroq ro'yxatdan o'ting",
    "Нужны люди на подработку, от 5000 руб в день, пишите в личку",
    "Зaрaбoток от 200$ в день, пиши в ЛС",
    "Казино дарит бонус, регистрируйся",
    "Make money from home, no experience, message me",
    "Hot girls 18+, check my profile",
    "Kun\u200biga 500$ ish\u200blang, lich\u200bkaga yozing",
    "KRIPTO SIGNAL! Kafolatlangan daromad, lichkaga yozing",
    'Assalomu alaykum! Onlayn ish bor, haftasiga 300$ gacha topish mumkin. Qiziqqanlar lichkaga',
    "Pul kerakmi? Menga yozing, o'rgataman, kuniga 100$",
    'Талабалар учун иш, кунига 150 минг сўм, + деб ёзинг',
    'Ищу 3 человека, удалённо, доход от 1000$ в неделю, за подробностями в ЛС',
    'Нужны партнёры, пассивный доход, пишите +',
    'Looking for 5 people, make $200 a day from your phone, inbox me',
    'Free airdrop! Claim 500 USDT now, contact admin',
    'Aviator signal bepul, profilimga kiring',
    'Интим услуги, пишите в личку',
    'Investitsiya qiling, 2 kunda 2 barobar, shaxsiyga yozing',
    'Ставки на спорт, проход 95%, пиши в лс',
    "Telefoningiz orqali kuniga 200 ming so'm ishlab toping, lichkaga yozing",
    "Qizlar uchun uyda ish, oyiga 5 mln so'm daromad, + yozing",
    'Онлайн иш, ҳафтасига 2 млн сўм топиш мумкин, шахсийга ёзинг',
    'Набираю команду, заработок 500$ в неделю, пишите мне в личку',
    'Срочно нужны люди, 200$ в день, без опыта, + в лс',
    'Turn $100 into $1000 in 24 hours, DM me',
    "Mostbet promokod bilan bonus oling, ro'yxatdan o'ting",
    'Easy money from home, write me',
    'Kripto treyding signallari, 90% foyda, menga yozing',
    'Продам интимные видео, пиши в лс',
]
CLEAN = [
    "Assalomu alaykum, bugun dars bormi?",
    "Telefon sotiladi, 200$, lichkaga yozing",
    "Savolingiz bo'lsa lichkaga yozing",
    "Oylik 5 mln so'm, ish vaqti 9 dan 6 gacha",
    "Dasturchi kerak, maosh 1000$, shaxsiyga yozing",
    "Kazinoda pul ishlab bo'lmaydi, aldanmang",
    "Ehtiyot bo'ling: kuniga 500$ ishlang lichkaga yozing deganlar firibgar",
    "Bugun kuniga 8 soat ishladim, charchadim",
    "Bitcoin narxi 100 000$ bo'ldi",
    "Kriptovalyuta haqida nima deysizlar?",
    "Продаю велосипед, 5000 руб, пишите в личку",
    "Сколько ты зарабатываешь в день?",
    "Осторожно, мошенники пишут в личку про заработок",
    "Квартира сдаётся, 300$ в месяц, пишите в лс",
    "How much do you earn per day?",
    "Text me when you get home",
    "Signal yo'q, internet ishlamayapti, lichkaga yozing",
    "Ишга кетдим, кечроқ ёзаман",
    "Bank foizi va daromad solig'i haqida maqola o'qidim",
    "Kurs narxi 300 ming so'm, batafsil lichkaga yozing",
    "Menga lichkaga yozing, daromad solig'i bo'yicha yordam beraman",
    "Ofitsiant kerak, kuniga 150 ming so'm, lichkaga yozing",
    'Treyding kitobi bormi kimda? Lichkaga yozib yuboring',
    'Конференция по инвестициям завтра, вопросы пишите в лс',
    'Кто работает удалённо? Как вам?',
    'Нужен курьер, 5000 руб в день, пишите в лс',
    'Homework is due, message me if you need help',
    'Bugun futbolda kim yutadi?',
    "Uyda o'tirib zerikdim, kim o'yin o'ynaydi",
    "Tushlik 30 ming so'm bo'ldi",
    'Kripto kursi haqida savol bor, shaxsiyga yozsam maylimi',
    'Компания показала прибыль 5 млн долларов',
    'Can you text me the invoice? Profits look good',
    "Ingliz tili kursi, oyiga 400 ming so'm, lichkaga yozing",
    'Mashina sotiladi 12000$, bezovta qilmang, lichkaga yozing',
    "Ertaga majlis bor, kim kelsa + qo'ying",
    "Sotuvchi kerak, oylik 3 mln so'm, menga yozing",
    'Сдаю комнату, 200$ в месяц, без посредников, пишите в личку',
    'Набор на бесплатный курс python, регистрируйтесь',
    "Kim daromad deklaratsiyasini to'ldirishni biladi? Menga yozing",
    'My salary is $500 per week, is that ok?',
    'Free tickets for the concert, message me',
    "Uy ijaraga beriladi, kuniga 300 ming so'm, menga yozing",
    'Сигнал пропал, напишите в личку кто знает',
    'Bonus tushdimi hammaga?',
    "",
]
HIDDEN = ["t . me/spam ga kiring", "spam[.]com", "spam (dot) com", "spam . com ga kiring", "сайт.рф", "t.me / spam", "spam [nuqta] uz"]
NOT_HIDDEN = [
    "Keldi. Com degan narsa nima?", "main.py faylni oching", "Node.js o'rganyapman", "Narxi 5.000 so'm",
    "soat 10.00 da", "ok. rahmat", "Bordim . Uzoq ekan", "arr[.] nima?", "Привет.как дела", "",
]


def main() -> int:
    fails = []
    for name, func, cases, want in (
        ('spam', lambda t: check_text(t).is_spam, SPAM, True),
        ('toza', lambda t: check_text(t).is_spam, CLEAN, False),
        ('yashirin havola', has_hidden_link, HIDDEN, True),
        ('havola emas', has_hidden_link, NOT_HIDDEN, False),
    ):
        bad = [t for t in cases if func(t) != want]
        print(f'{name}: {len(cases) - len(bad)}/{len(cases)}')
        fails += [f'{name}: {t!r} {check_text(t)}' for t in bad]

    # Ataylab yozilgan uzun matn botni qotirib qo'ymasligi kerak
    for text in ('a' * 4096, '1 ' * 2048, 'пиши ' * 800, '[ ' * 2048, 'a-' * 2048):
        start = time.perf_counter()
        check_text(text), has_hidden_link(text)
        if time.perf_counter() - start > 0.2:
            fails.append(f'sekin: {text[:10]!r}')

    for line in fails:
        print('FAIL', line)
    print('XATO' if fails else "BARCHA TESTLAR O'TDI")
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
