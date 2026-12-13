"""Translation lookup. Texts live in locales/<lang>.json, separate from analytical code."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

LOCALE_DIR = Path(__file__).resolve().parent.parent / "locales"
LANGUAGES = {"en": "English", "ru": "Русский"}
DEFAULT_LANG = "en"


@lru_cache(maxsize=None)
def _load(lang: str) -> dict[str, str]:
    path = LOCALE_DIR / f"{lang}.json"
    return json.loads(path.read_text(encoding="utf-8"))


class Translator:
    def __init__(self, lang: str = DEFAULT_LANG) -> None:
        self.lang = lang if lang in LANGUAGES else DEFAULT_LANG
        self._t = _load(self.lang)
        self._fallback = _load(DEFAULT_LANG)

    def __call__(self, key: str, /, **kwargs) -> str:
        text = self._t.get(key) or self._fallback.get(key) or key
        if kwargs:
            try:
                return text.format(**kwargs)
            except (KeyError, ValueError, IndexError):
                return text
        return text

    def has(self, key: str) -> bool:
        return key in self._t or key in self._fallback


def missing_keys(lang: str) -> set[str]:
    """Keys present in English but not in ``lang`` (used by tests)."""
    return set(_load(DEFAULT_LANG)) - set(_load(lang))
