"""Xabarda havola yoki spam borligini aniqlash."""
import re
from typing import Optional, Tuple

from clearbot.config import config
from clearbot.spam_filter import check_text, has_hidden_link


# @username: 5-32 belgi. Oldida harf/raqam/nuqta bo'lmasligi -> email ichidagi @ tutilmaydi.
MENTION_RE = re.compile(r'(?<![a-zA-Z0-9_@./])@([a-zA-Z][a-zA-Z0-9_]{4,31})\b')


# Reklama konteksti: @mention FAQAT shu so'zlar bilan birga kelganda spam hisoblanadi.
# Shunday qilib guruhda odamlar bir-birini "@ali" deb chaqirsa jazolanmaydi.
PROMO_CONTEXT_RE = re.compile(
    r'(kanal|kanalim|kanalga|obuna|subscri|join\s|guruhim|guruhga\s*kir|'
    r'reklama|aksiya|chegirma|promo\s?kod|bepul\s*(kurs|darslik|kitob)|'
    r'pul\s*ishla|daromad|investitsiya|kazino|casino|stavka|bukmeker|'
    r'yozila|buyurtma|zakaz|sotiladi|arzon\s*narx)',
    re.IGNORECASE
)


def _is_promo_mention(text: str) -> bool:
    """@mention reklamaga o'xshaydimi.

    MUHIM: ilgari har qanday @username (5+ belgi) reklama deb bloklanardi —
    "Salom @Shahriyor qalaysan" ham ban olib kelardi. Endi faqat:
      - reklama konteksti bo'lsa (kanal/obuna/reklama/...), yoki
      - bitta xabarda 3+ mention bo'lsa (mention-spam), yoki
      - BLOCK_MENTIONS=true qo'yilgan bo'lsa.
    """
    mentions = [m for m in MENTION_RE.findall(text)
                if m.lower() != (config.BOT_USERNAME or '').lower()]
    if not mentions:
        return False
    if config.BLOCK_MENTIONS:
        return True
    if len(mentions) >= 3:
        return True
    return bool(PROMO_CONTEXT_RE.search(text))


def contains_link(text: str) -> bool:
    if not text:
        return False
    if any(pattern.search(text) for pattern in config.LINK_PATTERNS):
        return True
    if has_hidden_link(text):
        return True
    return _is_promo_mention(text)


def text_spam_reason(message) -> Optional[str]:
    """Havolasiz spam bo'lsa sababini, bo'lmasa None qaytaradi."""
    if not config.TEXT_SPAM_FILTER:
        return None
    result = check_text(getattr(message, 'text', None) or getattr(message, 'caption', None) or "")
    return '+'.join(result.reasons) if result.is_spam else None


def _hidden_link_entity(message) -> Optional[str]:
    """Matn ostiga YASHIRILGAN havolani topadi (text_link).

    Telegram'da "Bu yerni bosing" so'zining ostiga havola yashirish mumkin —
    matnning o'zida hech qanday link ko'rinmaydi. Ilgari bot entity'larni
    umuman o'qimasdi va bunday reklama bemalol o'tib ketardi.
    """
    for ents in (getattr(message, 'entities', None), getattr(message, 'caption_entities', None)):
        for ent in (ents or ()):
            if getattr(ent, 'type', None) == 'text_link' and getattr(ent, 'url', None):
                return ent.url
    return None


def message_has_link(message) -> Tuple[bool, str]:
    """Xabarda reklama/havola bormi. (bor_yoq, sabab) qaytaradi."""
    text = (getattr(message, 'text', None) or getattr(message, 'caption', None) or "")
    if contains_link(text):
        return True, 'matn'
    hidden = _hidden_link_entity(message)
    if hidden:
        return True, f'yashirin_havola:{hidden[:80]}'
    return False, ''
