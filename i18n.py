"""Language layer for the Ehalaty bot: Arabic (default), English and Russian.

The key is the Arabic text used in bot.py, so the Arabic is always the
fallback: a text that has no translation yet shows in Arabic instead of
showing an empty message. The active language lives in a context variable,
so any function that builds a message picks it up without threading a
parameter through every call.
"""
import contextvars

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
