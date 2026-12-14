"""Language layer for the Ehalaty bot: Arabic (default), English and Russian.

The key is the Arabic text used in bot.py, so the Arabic is always the
fallback: a text that has no translation yet shows in Arabic instead of
showing an empty message. The active language lives in a context variable,
so any function that builds a message picks it up without threading a
parameter through every call.
"""
import contextvars
import re

from tr_en import EN
from tr_ru import RU

DEFAULT_LANG = "ar"
LANGS = ("ar", "en", "ru")
LANG_LABEL = {"ar": "🇪🇬 عربي", "en": "🇬🇧 English", "ru": "🇷🇺 Русский"}
TR = {"en": EN, "ru": RU}

_lang = contextvars.ContextVar("ehalaty_lang", default=DEFAULT_LANG)


def normalise(lang):
    return lang if lang in LANGS else DEFAULT_LANG


def set_lang(lang):
    _lang.set(normalise(lang))


def current_lang():
    return _lang.get()


def tr(text, lang=None):
    """The text in the active language, or in Arabic when it has no translation."""
    target = normalise(lang) if lang else _lang.get()
    if target == DEFAULT_LANG or not isinstance(text, str):
        return text
    return TR.get(target, {}).get(text) or text


class Labels(dict):
    """A label map (channel/group/bot, statuses) that translates what it returns."""

    def get(self, key, default=None):
        value = super().get(key, default)
        return tr(value) if isinstance(value, str) else value

    def __getitem__(self, key):
        return tr(super().__getitem__(key))

# ---------------------------------------------------------------- plurals
# A number followed by a unit needs the right form: Russian has three forms
# (1 балл, 2 балла, 5 баллов) and English needs the singular for 1.
_RU_FORMS = {
    "балл": ("балл", "балла", "баллов"),
    "место": ("место", "места", "мест"),
    "час": ("час", "часа", "часов"),
    "символ": ("символ", "символа", "символов"),
    "участник": ("участник", "участника", "участников"),
    "приглашение": ("приглашение", "приглашения", "приглашений"),
    "доказательство": ("доказательство", "доказательства", "доказательств"),
    "день": ("день", "дня", "дней"),
    "страница": ("страница", "страницы", "страниц"),
}
_RU_LOOKUP = {form: forms for forms in _RU_FORMS.values() for form in forms}

_EN_FORMS = {
    "point": "points", "slot": "slots", "hour": "hours", "character": "characters",
    "member": "members", "invite": "invites", "day": "days",
}
_EN_LOOKUP = {form: one for one, forms in _EN_FORMS.items() for form in (one, forms)}

_NUM_UNIT = re.compile(r"(\d+)\s+([A-Za-z\u0430-\u044f\u0451\u0410-\u042f\u0401]+)")


def ru_form(n, forms):
    """1 балл / 2 балла / 5 баллов, including 11-14 and 21."""
    n = abs(int(n))
    if n % 10 == 1 and n % 100 != 11:
        return forms[0]
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return forms[1]
    return forms[2]


def localise(text):
    """Fix "1 баллов" / "1 points" in a message that is already formatted."""
    lang = _lang.get()
    if not isinstance(text, str) or lang == DEFAULT_LANG:
        return text

    def swap(match):
        number, word = match.group(1), match.group(2)
        low = word.lower()
        if lang == "ru":
            forms = _RU_LOOKUP.get(low)
            if not forms:
                return match.group(0)
            return "%s %s" % (number, ru_form(int(number), forms))
        one = _EN_LOOKUP.get(low)
        if not one:
            return match.group(0)
        return "%s %s" % (number, one if int(number) == 1 else _EN_FORMS[one])

    return _NUM_UNIT.sub(swap, text)
