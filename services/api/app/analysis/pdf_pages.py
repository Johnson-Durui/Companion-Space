"""Read, draw and search one page of a PDF without parsing the rest of the file.

A student drops a 400-page textbook because of one page. Only that page is read here, and each
passage keeps its place on the paper, so a teacher can point at it.
"""

from __future__ import annotations

import ctypes
import re
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from statistics import median

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

# PDFium is not thread-safe. Every call into it, here and in the document parser, holds this lock.
PDFIUM_LOCK = threading.RLock()

type Box = tuple[float, float, float, float]

_GRID = 10_000
_MAX_CHARACTERS = 20_000
_MAX_DRAWN_OBJECTS = 4_000
_COLUMNS, _ROWS = 60, 80
_CJK = re.compile(r"[\u3000-\u303f\u3400-\u9fff\uf900-\ufaff\uff00-\uffef]")


@dataclass(frozen=True, slots=True)
class PageBlock:
    """One passage and its place, as shares of the page measured from the top left corner.

    The text of a figure is only what is written inside it; the drawing itself is not read.
    """

    text: str
    bbox: Box
    height: float = 0.0
    figure: bool = False


@dataclass(frozen=True, slots=True)
class PdfPage:
    text: str
    blocks: tuple[PageBlock, ...]
    has_figures: bool


@contextmanager
def _opened(path: Path, page_no: int) -> Iterator[pdfium.PdfPage]:
    with PDFIUM_LOCK:
        try:
            document = pdfium.PdfDocument(path)
        except pdfium.PdfiumError as exc:
            raise ValueError("PDF file is damaged or unsupported") from exc
        try:
            if not 1 <= page_no <= len(document):
                raise ValueError("The PDF has no such page")
            page = document[page_no - 1]
            try:
                yield page
            finally:
                page.close()
        finally:
            document.close()


def draw_pdf_page(path: Path, page_no: int, destination: Path, *, longest_side: int = 1600, quality: int = 85) -> None:
    with _opened(path, page_no) as page:
        longest = max(page.get_width(), page.get_height()) or 1
        bitmap = page.render(scale=longest_side / longest, fill_color=(255, 255, 255, 255))
        try:
            image = bitmap.to_pil().convert("RGB")
        finally:
            bitmap.close()
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_suffix(".part")
    image.save(partial, format="JPEG", quality=quality, optimize=True)
    partial.replace(destination)


def read_pdf_page(path: Path, page_no: int, *, most_blocks: int = 12) -> PdfPage:
    with _opened(path, page_no) as page:
        textpage = page.get_textpage()
        try:
            lines = _lines(page, textpage)
        finally:
            textpage.close()
        figures = _figures(page)
    lines, figures = _with_labels(lines, figures)
    passages = _paragraphs(lines)
    return PdfPage(
        text="\n\n".join(block.text for block in _in_reading_order(passages, figures) if block.text),
        blocks=tuple(_at_most(_in_reading_order(_without_running_heads(passages), figures), most_blocks)),
        has_figures=bool(figures),
    )


def pdf_region_text(path: Path, page_no: int, region: Sequence[float]) -> str:
    """Return the text a student framed, whatever the rotation of the page."""
    with _opened(path, page_no) as page:
        corners = [_to_page(page, region[0], region[1]), _to_page(page, region[2], region[3])]
        left, right = sorted(corner[0] for corner in corners)
        bottom, top = sorted(corner[1] for corner in corners)
        textpage = page.get_textpage()
        try:
            raw = textpage.get_text_bounded(left=left, bottom=bottom, right=right, top=top)
        finally:
            textpage.close()
    joined = ""
    for line in raw.replace("\r", "\n").split("\n"):
        if words := " ".join(line.split()):
            joined = _join(joined, words)
    return joined


def _to_share(page: pdfium.PdfPage, x: float, y: float) -> tuple[float, float]:
    device_x, device_y = ctypes.c_int(), ctypes.c_int()
    pdfium_c.FPDF_PageToDevice(page, 0, 0, _GRID, _GRID, 0, x, y, device_x, device_y)
    return device_x.value / _GRID, device_y.value / _GRID


def _to_page(page: pdfium.PdfPage, x: float, y: float) -> tuple[float, float]:
    page_x, page_y = ctypes.c_double(), ctypes.c_double()
    pdfium_c.FPDF_DeviceToPage(page, 0, 0, _GRID, _GRID, 0, round(x * _GRID), round(y * _GRID), page_x, page_y)
    return page_x.value, page_y.value


def _share_box(page: pdfium.PdfPage, left: float, bottom: float, right: float, top: float) -> Box:
    first, second = _to_share(page, left, bottom), _to_share(page, right, top)
    x0, x1 = sorted((first[0], second[0]))
    y0, y1 = sorted((first[1], second[1]))
    return tuple(round(max(0.0, min(1.0, value)), 4) for value in (x0, y0, x1, y1))  # type: ignore[return-value]


def _union(boxes: Sequence[Box]) -> Box:
    return (
        min(box[0] for box in boxes), min(box[1] for box in boxes),
        max(box[2] for box in boxes), max(box[3] for box in boxes),
    )


def _lines(page: pdfium.PdfPage, textpage: pdfium.PdfTextPage) -> list[PageBlock]:
    lines: list[PageBlock] = []
    characters: list[str] = []
    boxes: list[Box] = []

    def finish() -> None:
        text = " ".join("".join(characters).split())
        if text and boxes:
            line = PageBlock(text, _union(boxes), median(box[3] - box[1] for box in boxes))
            if lines and _same_line(lines[-1], line):
                lines[-1] = PageBlock(
                    _join(lines[-1].text, text), _union((lines[-1].bbox, line.bbox)), max(lines[-1].height, line.height),
                )
            else:
                lines.append(line)
        characters.clear()
        boxes.clear()

    for index in range(min(textpage.count_chars(), _MAX_CHARACTERS)):
        code = pdfium_c.FPDFText_GetUnicode(textpage, index)
        if code in (0x0A, 0x0D):
            finish()
            continue
        if not code or code == 0xFFFE:
            continue
        character = chr(code)
        characters.append(" " if character.isspace() or ord(character) < 32 else character)
        if character.isspace() or pdfium_c.FPDFText_IsGenerated(textpage, index):
            continue
        box = _share_box(page, *textpage.get_charbox(index))
        if box[2] > box[0] and box[3] > box[1]:
            boxes.append(box)
    finish()
    return lines


def _same_line(before: PageBlock, after: PageBlock) -> bool:
    """PDFium starts a new line after a very flat sign such as 一 when the page is stored sideways."""
    height = max(before.height, after.height)
    middles = (before.bbox[1] + before.bbox[3]) / 2, (after.bbox[1] + after.bbox[3]) / 2
    return abs(middles[0] - middles[1]) < height / 2 and -height / 2 < after.bbox[0] - before.bbox[2] < height


def _join(before: str, after: str) -> str:
    if not before:
        return after
    if before.endswith("-") and after[:1].islower() and before[-2:-1].isalpha():
        return before[:-1] + after
    if _CJK.match(before[-1]) or _CJK.match(after[0]):
        return before + after
    return f"{before} {after}"


def _paragraphs(lines: Sequence[PageBlock]) -> list[PageBlock]:
    blocks: list[PageBlock] = []
    for index, line in enumerate(lines):
        previous = lines[index - 1] if index else None
        if previous is None or not _continues(blocks[-1], previous, line, lines):
            blocks.append(line)
            continue
        last = blocks[-1]
        blocks[-1] = replace(last, text=_join(last.text, line.text), bbox=_union((last.bbox, line.bbox)))
    return blocks


def _continues(paragraph: PageBlock, previous: PageBlock, line: PageBlock, lines: Sequence[PageBlock]) -> bool:
    height = max(line.height, 0.001)
    if not 0.8 <= height / max(previous.height, 0.001) <= 1.25:
        return False
    # A new indent starts a paragraph; a jump far to the left leaves a centred line such as a caption.
    if line.bbox[0] - paragraph.bbox[0] > height * 0.9 or previous.bbox[0] - line.bbox[0] > height * 6:
        return False
    # Only a line that runs to the edge of its column can go on after a wide gap; a short one ends its paragraph.
    column = [other for other in lines if abs(other.bbox[0] - previous.bbox[0]) < 0.12]
    full = max(other.bbox[2] for other in column) - previous.bbox[2] <= height * 1.5 and len(previous.text) > 12
    gap = line.bbox[1] - previous.bbox[3]
    return -height < gap <= height * (1.7 if full else 0.95)


def _in_reading_order(passages: Sequence[PageBlock], figures: Sequence[PageBlock]) -> list[PageBlock]:
    """Keep the order of the text and put each figure after the last passage that stands above it."""
    ordered = list(passages)
    for figure in figures:
        above = [
            index for index, block in enumerate(ordered)
            if block.bbox[3] <= figure.bbox[1] + 0.02 and block.bbox[0] < figure.bbox[2] and block.bbox[2] > figure.bbox[0]
        ]
        ordered.insert(max(above) + 1 if above else 0, figure)
    return ordered


def _without_running_heads(passages: Sequence[PageBlock]) -> list[PageBlock]:
    body = [
        block for block in passages
        if not (len(block.text) <= 60 and (block.bbox[3] < 0.085 or block.bbox[1] > 0.935))
    ]
    return body if len(body) >= 3 else list(passages)


def _at_most(blocks: Sequence[PageBlock], limit: int) -> list[PageBlock]:
    """Merge neighbours until a teacher can point at each passage: close ones first, short ones first."""
    merged = list(blocks)

    def cost(index: int) -> float:
        first, second = merged[index], merged[index + 1]
        apart = abs(second.bbox[1] - first.bbox[3]) + abs(second.bbox[0] - first.bbox[0]) / 2
        return apart + (len(first.text) + len(second.text)) / 1_500 + (0.5 if first.figure or second.figure else 0)

    while len(merged) > limit:
        index = min(range(len(merged) - 1), key=cost)
        first, second = merged[index], merged[index + 1]
        merged[index:index + 2] = [PageBlock(
            "\n".join(text for text in (first.text, second.text) if text), _union((first.bbox, second.bbox)),
            max(first.height, second.height), first.figure and second.figure,
        )]
    return merged


def _figures(page: pdfium.PdfPage) -> list[PageBlock]:
    """Find pictures, and places where enough is drawn that the text alone would leave something out."""
    figures: list[Box] = []
    drawn: list[Box] = []
    kinds = (pdfium_c.FPDF_PAGEOBJ_IMAGE, pdfium_c.FPDF_PAGEOBJ_PATH, pdfium_c.FPDF_PAGEOBJ_SHADING)
    for number, element in enumerate(page.get_objects(filter=kinds, max_depth=3)):
        if number >= _MAX_DRAWN_OBJECTS:
            break
        try:
            box = _share_box(page, *element.get_bounds())
        except pdfium.PdfiumError:
            continue
        width, height = box[2] - box[0], box[3] - box[1]
        if element.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
            if width * height >= 0.03:
                figures.append(box)
        elif width < 0.85 and width > 0.002 and height > 0.002:
            drawn.append(box)
    figures.extend(_drawings(drawn))
    apart: list[Box] = []
    for box in sorted(figures, key=lambda item: (item[1], item[0])):
        if apart and min(box[2], apart[-1][2]) > max(box[0], apart[-1][0]) and box[1] < apart[-1][3]:
            apart[-1] = _union((apart[-1], box))
        else:
            apart.append(box)
    return [PageBlock("", box, figure=True) for box in apart]


def _drawings(boxes: Sequence[Box]) -> list[Box]:
    """Group drawn shapes that touch on a coarse grid; a frame or an underline alone is no drawing."""
    cells: dict[tuple[int, int], list[int]] = {}
    for number, box in enumerate(boxes):
        for column in range(int(box[0] * _COLUMNS), min(_COLUMNS - 1, int(box[2] * _COLUMNS)) + 1):
            for row in range(int(box[1] * _ROWS), min(_ROWS - 1, int(box[3] * _ROWS)) + 1):
                cells.setdefault((column, row), []).append(number)
    groups: list[Box] = []
    unseen = set(cells)
    while unseen:
        reach, members = [unseen.pop()], set()
        while reach:
            column, row = reach.pop()
            members.update(cells[column, row])
            for step in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
                neighbour = (column + step[0], row + step[1])
                if neighbour in unseen:
                    unseen.remove(neighbour)
                    reach.append(neighbour)
        area = _union([boxes[number] for number in members])
        if len(members) >= 5 and (area[2] - area[0]) * (area[3] - area[1]) >= 0.03:
            groups.append(area)
    return groups


def _with_labels(
    lines: Sequence[PageBlock], figures: Sequence[PageBlock],
) -> tuple[list[PageBlock], list[PageBlock]]:
    """Move the short labels written inside a figure out of the running text and into the figure."""
    labels: list[list[PageBlock]] = [[] for _ in figures]
    running: list[PageBlock] = []
    for line in lines:
        x, y = (line.bbox[0] + line.bbox[2]) / 2, (line.bbox[1] + line.bbox[3]) / 2
        inside = next((
            index for index, figure in enumerate(figures)
            if figure.bbox[0] - 0.02 <= x <= figure.bbox[2] + 0.02
            and figure.bbox[1] - 0.01 <= y <= figure.bbox[3] + 0.005 and len(line.text) <= 24
        ), None)
        running.append(line) if inside is None else labels[inside].append(line)
    return running, [
        replace(figure, text=" ".join(label.text for label in found)[:240],
                bbox=_union([figure.bbox, *(label.bbox for label in found)]))
        for figure, found in zip(figures, labels)
    ]
