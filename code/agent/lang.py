"""Copy-language vs audience-language check (problem statement: "for a language
comparison, check both the language of the ad copy and the audience's language
setting"). Script detection is enough to catch a copy shown to an audience whose
language uses a different script; same-script differences are left to the LLM."""
from __future__ import annotations

import unicodedata

SCRIPT_OF_LANG = {
    "en": "Latin", "es": "Latin", "fr": "Latin", "de": "Latin", "pt": "Latin", "it": "Latin", "nl": "Latin",
    "id": "Latin", "ms": "Latin", "tl": "Latin", "vi": "Latin", "tr": "Latin", "pl": "Latin",
    "hi": "Devanagari", "mr": "Devanagari", "ne": "Devanagari", "te": "Telugu", "ta": "Tamil", "kn": "Kannada",
    "ml": "Malayalam", "bn": "Bengali", "gu": "Gujarati", "pa": "Gurmukhi", "ja": "Japanese", "zh": "Han",
    "ko": "Hangul", "ar": "Arabic", "ru": "Cyrillic", "th": "Thai",
}
_NAME_HINTS = [("DEVANAGARI", "Devanagari"), ("TELUGU", "Telugu"), ("TAMIL", "Tamil"), ("KANNADA", "Kannada"),
               ("MALAYALAM", "Malayalam"), ("BENGALI", "Bengali"), ("GUJARATI", "Gujarati"), ("GURMUKHI", "Gurmukhi"),
               ("HIRAGANA", "Japanese"), ("KATAKANA", "Japanese"), ("CJK", "Han"), ("HANGUL", "Hangul"),
               ("ARABIC", "Arabic"), ("CYRILLIC", "Cyrillic"), ("THAI", "Thai"), ("LATIN", "Latin")]


def script_of(text: str | None) -> str | None:
    counts: dict[str, int] = {}
    for ch in text or "":
        if not ch.isalpha():
            continue
        name = unicodedata.name(ch, "")
        for hint, script in _NAME_HINTS:
            if hint in name:
                counts[script] = counts.get(script, 0) + 1
                break
    if not counts:
        return None
    if counts.get("Japanese") and counts.get("Han"):  # kana + kanji = Japanese
        counts["Japanese"] += counts.pop("Han")
    return max(counts, key=counts.get)


def language_match(copy: str | None, audience_language: str | None) -> tuple[bool | None, str | None, str | None]:
    """(match, copy_script, expected_script); match None when it can't be judged."""
    cs = script_of(copy)
    exp = SCRIPT_OF_LANG.get((audience_language or "").split("-")[0].lower())
    if not cs or not exp:
        return None, cs, exp
    return cs == exp, cs, exp
