"""Find out which word of a dictation each piece of a transcribed sheet belongs to."""

from __future__ import annotations

import re
from collections.abc import Sequence
from difflib import SequenceMatcher
from functools import lru_cache
from typing import NamedTuple

from app.learning.answer_marking import same_spelling, spelling

_CIRCLED = {0x2460 + number: f"{number + 1}. " for number in range(20)}
_NUMBER = re.compile(
    r"(?m)(?:^|(?<=\s))(?:[(\uff08]\s*(\d{1,3})\s*[)\uff09]|(\d{1,3})\s*(?:[.\uff0e:\uff1a](?!\d)|[\u3001)\uff09]))[^\S\n]*",
)
_BARE_NUMBER = re.compile(r"(?m)^[^\S\n]*(\d{1,3})[^\S\n]+(?=\D)")
_BULLET = re.compile(r"^\s*[-*\u2022\u00b7]\s+")
_BETWEEN_WORDS = re.compile(r"[,\uff0c\u3001;\uff1b\t]|\s{2,}")
_RELATED = 0.4  # how alike a line and a word must be, if only that speaks for the pair


class Written(NamedTuple):
    text: str
    doubtful: bool = False


@lru_cache(maxsize=4096)
def _likeness(line: str, word: str) -> float:
    if same_spelling(line, word):
        return 1.0
    return SequenceMatcher(None, spelling(line).casefold(), spelling(word).casefold(), autojunk=False).ratio()


def _numbers(page: str, count: int) -> list[tuple[int, int, int]]:
    """(number, start, end) of each number that counts the words, not one that belongs to a word."""
    taken: list[tuple[int, int, int]] = []
    for match in _NUMBER.finditer(page):
        number = int(match[1] or match[2])
        starts_line = not page[:match.start()].rpartition("\n")[2].strip()
        rest = page[match.end():].partition("\n")[0]
        if 1 <= number <= count and (starts_line or (rest.strip() and taken and number > taken[-1][0])):
            taken.append((number, match.start(), match.end()))
    if taken:
        return taken
    bare = [(int(match[1]), match.start(), match.end()) for match in _BARE_NUMBER.finditer(page)]
    bare = [entry for entry in bare if 1 <= entry[0] <= count]
    counts_up = all(before[0] < after[0] for before, after in zip(bare, bare[1:], strict=False))
    return bare if len(bare) > 1 and counts_up else []


def _lines(text: str) -> list[str]:
    return [line for raw in text.split("\n") if (line := _BULLET.sub("", raw).strip())]


def _pair(lines: Sequence[str], words: Sequence[str], *, related_only: bool = False) -> dict[int, int]:
    """word -> line, both in their order. Alike belongs together; a wrong word takes the place that is left."""
    def worth(line: int, word: int) -> float:
        likeness = _likeness(lines[line], words[word])
        return likeness + 0.1 if likeness >= _RELATED or not related_only else 0.0

    best = [[0.0] * (len(words) + 1) for _ in range(len(lines) + 1)]
    for line in reversed(range(len(lines))):
        for word in reversed(range(len(words))):
            best[line][word] = max(
                worth(line, word) + best[line + 1][word + 1], best[line + 1][word], best[line][word + 1],
            )
    pairs: dict[int, int] = {}
    line = word = 0
    while line < len(lines) and word < len(words):
        value = worth(line, word)
        if value and best[line][word] == value + best[line + 1][word + 1]:
            pairs[word] = line
            line, word = line + 1, word + 1
        elif best[line][word] == best[line][word + 1]:
            word += 1
        else:
            line += 1
    return pairs


def read_sheet(page: str, words: Sequence[str]) -> dict[int, Written]:
    """What stands at each place of the sheet. A place with nothing on it is left out."""
    page = page.translate(_CIRCLED)
    numbers = _numbers(page, len(words))
    if not numbers:
        lines = _lines(page)
        if len(lines) < len(words) and not any(_BETWEEN_WORDS.search(word) for word in words):
            lines = [part.strip() for line in lines for part in _BETWEEN_WORDS.split(line) if part.strip()]
            if len(lines) == 1 and not any(" " in word for word in words):
                lines = lines[0].split()
        return {word: Written(lines[line]) for word, line in _pair(lines, words).items()}

    sheet: dict[int, Written] = {}
    numbered = {number - 1 for number, _, _ in numbers}
    loose = _lines(page[:numbers[0][1]])
    before_first = [place for place in range(min(numbered)) if numbers[0][0] - 1 == min(numbered)]
    for place, line in _pair(loose, [words[place] for place in before_first], related_only=True).items():
        sheet[before_first[place]] = Written(loose[line])
    for position, (number, _, end) in enumerate(numbers):
        place = number - 1
        stop = numbers[position + 1][1] if position + 1 < len(numbers) else len(page)
        lines = _lines(page[end:stop])
        if not lines:
            continue
        text, more = lines[0], lines[1:]
        while more and _likeness(f"{text} {more[0]}", words[place]) > _likeness(text, words[place]):
            text, more = f"{text} {more[0]}", more[1:]
        sheet[place] = Written(text, doubtful=place in sheet)
        free = [other for other in range(place + 1, len(words)) if other not in numbered]
        free = [other for offset, other in enumerate(free) if other == place + 1 + offset]
        for other, line in _pair(more, [words[other] for other in free]).items():
            sheet[free[other]] = Written(more[line])
    return sheet
