"""What the front of a dictation card says. It asks for a word, so the word itself must not be on it."""

from __future__ import annotations

import re
import unicodedata

from app.core.fixed_copy import fixed_copy

_HAN = re.compile(r"[\u3400-\u9fff]")
_ENOUGH = 6  # letters that a meaning needs besides the gap


def _letters(text: str) -> str:
    return "".join(filter(str.isalnum, unicodedata.normalize("NFKC", text).casefold()))


def _tells(text: str, word: str) -> bool:
    return _letters(word) in _letters(text)


def dictation_cue(front: str, word: str, meaning: str = "") -> str:
    """The front as it is if it doesn't tell the word, else the meaning with a gap, else how long the word is."""
    if front.strip() and not _tells(front, word):
        return front
    with_gap = re.sub(re.escape(word), "____", meaning, flags=re.IGNORECASE)
    if len(_letters(with_gap)) >= _ENOUGH and not _tells(with_gap, word):
        return with_gap
    words = word.split()
    if _HAN.search(word) or not words or not words[0][0].isalpha():
        return fixed_copy("dictation_cue_characters", count=len(_letters(word)))
    if len(words) > 3:
        return fixed_copy("dictation_cue_sentence", count=len(words), first=words[0])
    return fixed_copy("dictation_cue_letters", count=len(_letters(word)), first=words[0][0])
