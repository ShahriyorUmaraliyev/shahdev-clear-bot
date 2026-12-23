"""Havolasiz (matnli) spam va yashirilgan havolalarni aniqlash.

Tashqi xizmat yoki AI ishlatmaydi. Matn bir nechta BELGI bo'yicha baholanadi:
bitta belgi (masalan, faqat narx yoki faqat "lichkaga yozing") hech qachon
yetarli emas. Xabar spam bo'lishi uchun chaqiriq VA va'da birga kelishi shart.
Yagona istisno: qimor sayti + promokod/depozit, bu chaqiriqsiz ham reklama.

Yangi so'z qo'shganda tests/test_spam_filter.py ga ham misol qo'shing.
"""
import re
import unicodedata
from typing import List, NamedTuple

SPAM_THRESHOLD = 4

_INVISIBLE = re.compile('[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]')
_APOSTROPHES = str.maketrans({c: "'" for c in '`´ʻʼ‘’′'})

# Ko'rinishi bir xil harflar: "spаm" ichidagi kirillcha "а" kabi hiylalar uchun
_CYR_TO_LAT = str.maketrans('аеорсухікмтвн', 'aeopcyxikmtbh')
_LAT_TO_CYR = str.maketrans('aeopcyxikmtbh', 'аеорсухікмтвн')
_WORD = re.compile(r"[^\W\d_]+")
_LATIN = re.compile('[a-z]')
_CYRILLIC = re.compile('[а-яёўқғҳі]')


def _unmix(match) -> str:
    """Lotin va kirill aralashgan so'zni ko'pchilik harfi bo'yicha bitta alifboga keltiradi."""
    word = match.group()
    latin, cyrillic = len(_LATIN.findall(word)), len(_CYRILLIC.findall(word))
    if not latin or not cyrillic:
        return word
    return word.translate(_CYR_TO_LAT if latin >= cyrillic else _LAT_TO_CYR)


def normalize(text: str) -> str:
    text = unicodedata.normalize('NFKC', text or '')
    text = _INVISIBLE.sub('', text).translate(_APOSTROPHES).lower()
    return _WORD.sub(_unmix, text)


# ---------------------------------------------------------------- yashirilgan havola
_DOT = r'[\[({]\s?(?:\.|dot|nuqta|точка)\s?[\])}]'
_BRACKET_DOT = re.compile(rf'\s{_DOT}\s|{_DOT}')
_HIDDEN_LINK = re.compile(
    r'\bt\s?\.\s?me\s?/\s?[a-z0-9_+]'
    # nuqtadan OLDIN bo'shliq shart: "keldi. Com" kabi oddiy gap tutilmaydi
    r'|\b[a-z0-9-]{2,63}\s\.\s?(?:com|net|org|ru|uz|xyz|top)\b'
    r'|(?<![\w@.-])[а-яё0-9-]{2,63}\.(?:рф|бел|укр)\b'
)
_DOMAIN_AFTER_FIX = re.compile(r'\b[a-z0-9-]{2,63}\.[a-z]{2,10}\b')


def has_hidden_link(text: str) -> bool:
    """"t . me/spam", "spam[.]com", "сайт.рф" kabi yashirilgan havola bormi."""
    text = normalize(text)
    if _HIDDEN_LINK.search(text):
        return True
    fixed, count = _BRACKET_DOT.subn('.', text)
    return bool(count and _DOMAIN_AFTER_FIX.search(fixed))


# ---------------------------------------------------------------- matnli spam
class SpamResult(NamedTuple):
    is_spam: bool
    score: int
    reasons: List[str]


def _rx(*parts: str) -> re.Pattern:
    return re.compile(r'(?<!\w)(?:' + '|'.join(parts) + ')')


_AMOUNT = r'\d[\d\s.,]{0,12}'

# Chaqiriq: odamni shaxsiy chatga yoki ro'yxatdan o'tishga undash
_CALL = _rx(
    r"(?:lichka|shaxsiy|profil)\w*\s(?:\w+\s)?(?:yoz|kir|o't)\w*", r"(?:lichka|ls|lc)ga\b",
    r"\+\s?(?:qo'ying|yozing|deb)", r"ro'yxatdan\s?o't(?:ing|sangiz)",
    r"(?:личка|шахсий|профил)\w*\s(?:\w+\s)?(?:ёз|кир|ўт)\w*", r"(?:личка|лс)га\b", r"рўйхатдан\s?ўтинг",
    r"(?:пиш|напиш|жд)\w*\s(?:\w+\s){0,2}(?:в\s)?(?:лс|личк\w*|личные|директ)\b", r"в\s(?:лс|личку)\b",
    r"пиш(?:и|ите)\s?\+", r"ставь(?:те)?\s?\+", r"регистрируй\w*",
    r"(?:menga|bizga|менга|бизга)\s(?:yozing|ёзинг)", r"profil\w*\W{1,3}kir\w*", r"\+\s?(?:деб|қўйинг|ёзинг)",
    r"(?:dm|pm|inbox|message|text|write|contact)\s(?:me|us)\b(?!\s(?:the|when|if|once|your|a)\b)", r"contact\sadmin", r"claim\s(?:now|your|\d)", r"check\smy\s(?:bio|profile|channel)",
    r"(?:sign\sup|register)\s(?:now|today|here)", r"(?:link|ссылка)\s(?:in|в)\s(?:my\s)?(?:bio|профил\w+|описании)",
)
# Daromad va'dasi
_EARN = _rx(
    r"(?:pul|dollar)\s?(?:ishla|top)\w*", r"ishla(?:ng|b\s?top\w*|moqchi\w*)\b", r"daromad\w*(?!\w|\s?(?:solig|deklar))", r"pul\s(?:kerakmi|kerak\smi)", r"\d{1,3}\s?%\s(?:foyda|фойда|прибыл)", r"topish\s?mumkin", r"foyda\s?ol\w*",
    r"(?:пул|доллар)\s?(?:ишла|топ)\w*", r"ишла(?:нг|б\s?топ\w*)(?!\w)", r"даромад\w*(?!\w|\s?(?:солиғ|деклар))", r"пул\sкеракми", r"топиш\s?мумкин",
    r"зараб(?:о|а)т\w*", r"нужн\w+\s(?:люди|партн[её]ры)\W+\d", r"доход\w*", r"подработк\w*", r"работа\s(?:на\sдому|онлайн|удал[её]нно)", r"прибыл\w*",
    r"earn(?:ing|ings)?\b", r"make\s(?:money|[$€]\s?\d)", r"(?:easy|fast|quick)\s(?:money|cash)", r"turn\s[$€]\s?\d[\d,.]*\s(?:in)?to\b", r"(?:passive|extra|daily|weekly)\s(?:income|profit)", r"(?:\d{1,3}\s?%|big|high|guaranteed|crypto)\sprofits?\b",
)
_GAMBLE = _rx(
    r"[ck]a[sz]ino\w*", r"stavka\w*", r"1x\s?bet", r"mostbet", r"melbet", r"1\s?win\b", r"pin-?up\b", r"vavada", r"linebet", r"aviator\b", r"bukmeker\w*",
    r"казино\w*", r"ставк[аиу]\s(?:на\s)?спорт\w*", r"букмекер\w*", r"слот(?:ы|ов)\b", r"(?:online\s)?(?:slots|betting)\b",
)
_CRYPTO = _rx(
    r"(?:crypto|kripto|крипто)\w*", r"usdt\b", r"airdrop\w*", r"(?:trading|treyding|трейдинг)\w*",
    r"(?:signal|сигнал)\w*", r"(?:invest|инвест)\w*",
)
_BAIT = _rx(
    r"(?:kuniga|haftasiga|кунига|ҳафтасига|хафтасига)\b", r"(?:в|за)\s(?:день|неделю|сутки)\b", r"(?:per|a)\s(?:day|week)\b", r"daily\b",
    r"uy(?:da|dan)\s(?:o'tirib|chiqma\w*|turib)", r"уй(?:да|дан)\s(?:ўтириб|чиқма\w*)", r"(?:tajriba|тажриба)\s(?:shart|kerak|шарт|керак)\s?(?:emas|эмас)",
    r"без\s(?:опыта|вложений|риска)", r"no\s(?:experience|risk|investment)", r"(?:guaranteed|kafolat\w*|кафолат\w*|гарант\w*)",
    r"bonus\w*", r"бонус\w*", r"100\s?%", r"\d+\s(?:barobar|баробар)", r"free\b",
)
_MONEY = _rx(
    r"[$€]\s?\d", _AMOUNT + r"(?:\$|€|usd|dollar|so'm|ming|mln|долл|доллар|сўм|сум|минг|млн|руб|тыс|₽)",
)
# "+ deb yozing": o'zi ball bermaydi, faqat pul va'dasi bilan birga hisobga olinadi
_PLUS = _rx(r"\+\s?(?:deb|деб)", r"(?:пиш|став)\w*\s?\+")
_ADULT = _rx(r"intim\w*", r"интим\w*", r"(?:18\s?\+)", r"onlyfans", r"(?:hot|nude)\s(?:girls|photos|pics|video)\w*", r"эскорт\w*", r"eskort\w*")
# "Onlayn ish": o'zi ball bermaydi, chunki oddiy vakansiyalarda ham bor.
# Kunlik pul va'dasi va chaqiriq bilan birga kelsa, spam hisoblanadi
_ONLINE_JOB = _rx(
    r"(?:onlayn|online|masofaviy)\sish(?!\w)", r"masofadan\sish(?!\w)", r"(?:онлайн|масофавий)\sиш(?!\w)", r"масофадан\sиш(?!\w)",
    r"(?:онлайн|удал[её]нн\w+)[\s-]работ\w*", r"(?:online|remote)\s(?:job|work)\b",
)
# Qimor sayti bilan birga kelsa, chaqiriqsiz ham reklama hisoblanadi
_PROMO = _rx(
    r"promo\s?kod\w*", r"промо\s?код\w*", r"promo\s?code", r"(?:birinchi|биринчи)\s(?:depozit|депозит)\w*",
    r"(?:перв\w+|на|к|за)\sдепозит\w*", r"first\sdeposit", r"фриспин\w*", r"free\s?spins?\b",
)
_LOAN = _rx(r"kredit\w*", r"qarz\w*", r"кредит\w*", r"қарз\w*", r"займ\w*", r"loans?\b")
_LOAN_BAIT = _rx(
    r"(?:garov|kafil|foiz)siz\w*", r"(?:гаров|кафил|фоиз)сиз\w*", r"tezkor\s(?:kredit|qarz)", r"тезкор\s(?:кредит|қарз)",
    r"(?:karta|карта)(?:ngiz|нгиз)\w*", r"на\sкарту\b", r"без\s(?:отказ|справок|залог|поручител)\w*",
    r"without\scollateral", r"no\scredit\scheck", r"instant\s(?:loan|cash)",
)
# "Zakladka" brauzer yoki kitobniki ham bo'ladi, shuning uchun yonida savdo so'zi shart
_DRUG = _rx(
    r"(?:mefedron|gashish|marixuana|amfetamin|kokain|kladmen)\w*", r"(?:мефедрон|гашиш|марихуан|амфетамин|кокаин|кладмен|закладчик)\w*",
    r"(?:zakladk|закладк)\w*(?=[^\n]{0,60}\b(?:tovar|товар|yetkaz|етказ|доставк|gramm|грамм))",
)

# Yordam so'rayotgan odam ("kim biladi?") spamchi emas
_ASKING = _rx(
    r"kim\s(?:biladi|bilsa)", r"kimda\s(?:\w+\s)?bor", r"qaysi\sbank\w*", r"ким\s(?:билади|билса)", r"кимда\s(?:\w+\s)?бор",
    r"кто\s(?:знает|брал)", r"(?:does|has)\sanyone",
)
# Spam haqida OGOHLANTIRAYOTGAN odamni jazolamaslik uchun
_WARNING = _rx(
    r"aldan\w*", r"aldov\w*", r"firibgar\w*", r"ehtiyot\s?bo'l\w*", r"ishonma\w*",
    r"алдан\w*", r"фирибгар\w*", r"эҳтиёт\s?бўл\w*", r"ишонма\w*",
    r"мошенник\w*", r"осторожн\w*", r"развод\b", r"не\sверьте", r"scam\w*", r"beware", r"fraud\w*",
)

_SIGNALS = (
    ('chaqiriq', _CALL, 2), ('daromad', _EARN, 2), ('qimor', _GAMBLE, 2), ('kattalar', _ADULT, 2),
    ('kripto', _CRYPTO, 1), ('xo\'rak', _BAIT, 1), ('pul', _MONEY, 1), ('plus', _PLUS, 0),
    ('onlayn ish', _ONLINE_JOB, 0), ('promokod', _PROMO, 0), ('giyohvand', _DRUG, 2),
    ('kredit', _LOAN, 1), ('oson kredit', _LOAN_BAIT, 1),
)
_PROMISES = {'daromad', 'qimor', 'kattalar', 'kripto', 'plus', 'onlayn ish', 'giyohvand', 'kredit'}


def check_text(text: str) -> SpamResult:
    """Havolasiz matn spamga o'xshaydimi."""
    text = normalize(text)
    reasons = [name for name, pattern, _ in _SIGNALS if pattern.search(text)]
    score = sum(weight for name, _, weight in _SIGNALS if name in reasons)
    if _WARNING.search(text):
        score -= 3
    if _ASKING.search(text):
        score -= 1
    is_spam = score >= SPAM_THRESHOLD and 'chaqiriq' in reasons and bool(_PROMISES & set(reasons))
    if 'qimor' in reasons and 'promokod' in reasons and score >= 2:
        is_spam = True
    return SpamResult(is_spam, score, reasons)
