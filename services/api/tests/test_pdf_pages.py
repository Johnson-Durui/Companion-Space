import re
import threading
from pathlib import Path

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter, Transformation

from app.analysis.documents import DocumentParser
from app.analysis.pdf_pages import PDFIUM_LOCK, draw_pdf_page, pdf_region_text, read_pdf_page

PAGES = Path(__file__).resolve().parents[3] / "content" / "pages"
REFRACTION = PAGES / "refraction.pdf"


def _stored_sideways(source: Path, destination: Path, angle: int) -> Path:
    """The same page as some scanners store it: turned content, and a note telling readers to turn it back."""
    writer = PdfWriter()
    page = writer.add_page(PdfReader(source).pages[0])
    width, height = float(page.mediabox.width), float(page.mediabox.height)
    shift = {90: (height, 0), 180: (width, height), 270: (0, width)}[angle]
    page.add_transformation(Transformation().rotate(angle).translate(*shift))
    size = (width, height) if angle == 180 else (height, width)
    for box in (page.mediabox, page.cropbox, page.trimbox, page.bleedbox, page.artbox):
        box.lower_left, box.upper_right = (0, 0), size
    page.rotate(angle)
    writer.write(destination)
    return destination


def _scan(destination: Path) -> Path:
    paper = Image.new("RGB", (900, 1270), "white")
    ImageDraw.Draw(paper).text((120, 200), "scanned words", fill="black")
    paper.save(destination, format="PDF")
    return destination


def test_every_passage_keeps_its_place_on_the_paper() -> None:
    page = read_pdf_page(REFRACTION, 1)

    texts = [block.text for block in page.blocks]
    assert len(texts) <= 12
    heading = texts.index("二、铅笔为什么看起来折断了")
    figure, caption, explanation = page.blocks[heading + 1:heading + 4]
    assert figure.figure and "眼睛" in figure.text and "空气" in figure.text
    assert caption.text.startswith("图 1")
    assert explanation.text.startswith("笔尖反射的光") and explanation.text.endswith("断开了。")
    assert page.has_figures

    tops = [block.bbox[1] for block in page.blocks]
    assert tops == sorted(tops)
    for left, top, right, bottom in (block.bbox for block in page.blocks):
        assert 0 <= left < right <= 1 and 0 <= top < bottom <= 1


def test_running_heads_stay_in_the_text_but_not_among_the_places_to_point_at() -> None:
    page = read_pdf_page(REFRACTION, 1)

    assert "物理 · 光现象" in page.text and "CC0 1.0" in page.text
    assert not any("物理 · 光现象" in block.text or "CC0" in block.text for block in page.blocks)


def test_widely_set_lines_of_one_paragraph_stay_together() -> None:
    page = read_pdf_page(PAGES / "carving-the-boat.pdf", 1)

    classic = next(block.text for block in page.blocks if block.text.startswith("楚人"))
    assert classic.endswith("不亦惑乎？") and "所从坠。”舟止" in classic


def test_a_page_with_a_table_has_no_figure() -> None:
    page = read_pdf_page(PAGES / "conditional-probability.pdf", 1)

    assert not page.has_figures
    assert re.search(r"患病 99 1 100", page.text)


def test_the_framed_words_are_found() -> None:
    formula = next(block for block in read_pdf_page(REFRACTION, 1).blocks if "sin" in block.text and "=" in block.text)

    assert pdf_region_text(REFRACTION, 1, formula.bbox) == formula.text
    assert pdf_region_text(REFRACTION, 1, (0.0, 0.0, 0.05, 0.05)) == ""


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_a_page_stored_sideways_reads_the_way_it_is_seen(tmp_path: Path, angle: int) -> None:
    stored = _stored_sideways(REFRACTION, tmp_path / "stored.pdf", angle)
    upright, turned = read_pdf_page(REFRACTION, 1), read_pdf_page(stored, 1)

    assert [block.text for block in turned.blocks] == [block.text for block in upright.blocks]
    for seen, expected in zip(turned.blocks, upright.blocks):
        assert seen.bbox == pytest.approx(expected.bbox, abs=0.004)
    formula = next(block for block in upright.blocks if "sin" in block.text and "=" in block.text)
    assert pdf_region_text(stored, 1, formula.bbox) == formula.text


def test_a_drawn_page_has_the_asked_size_and_leaves_no_half_written_file(tmp_path: Path) -> None:
    draw_pdf_page(_stored_sideways(REFRACTION, tmp_path / "stored.pdf", 90), 1, tmp_path / "page.jpg", longest_side=400)

    with Image.open(tmp_path / "page.jpg") as drawn:
        assert drawn.height > drawn.width and drawn.height in range(399, 402)
    assert not (tmp_path / "page.part").exists()


def test_a_scan_has_a_picture_and_no_words(tmp_path: Path) -> None:
    page = read_pdf_page(_scan(tmp_path / "scan.pdf"), 1)

    assert page.text == "" and page.has_figures
    assert [block.figure for block in page.blocks] == [True]


def test_only_the_wanted_page_is_read(tmp_path: Path) -> None:
    writer = PdfWriter()
    for name in ("conditional-probability.pdf", "refraction.pdf", "carving-the-boat.pdf"):
        writer.append(PdfReader(PAGES / name))
    writer.write(tmp_path / "book.pdf")

    assert "折射定律" in read_pdf_page(tmp_path / "book.pdf", 2).text
    for number in (0, 4):
        with pytest.raises(ValueError, match="no such page"):
            read_pdf_page(tmp_path / "book.pdf", number)


def test_a_damaged_file_is_named_as_such(tmp_path: Path) -> None:
    (tmp_path / "broken.pdf").write_bytes(b"%PDF-1.7\nnothing here")
    with pytest.raises(ValueError, match="damaged"):
        read_pdf_page(tmp_path / "broken.pdf", 1)


def test_the_document_parser_waits_for_a_page_that_is_being_drawn(tmp_path: Path) -> None:
    finished = threading.Event()

    def parse() -> None:
        DocumentParser(max_pdf_pages=5).parse(REFRACTION, page_image_dir=tmp_path / "pages")
        finished.set()

    with PDFIUM_LOCK:
        worker = threading.Thread(target=parse)
        worker.start()
        assert not finished.wait(1.5)
    worker.join(30)
    assert finished.is_set()


@pytest.mark.parametrize("name", ["refraction", "conditional-probability", "carving-the-boat"])
def test_the_sample_pages_are_printed_from_their_source(name: str) -> None:
    source = (PAGES / f"{name}.html").read_text(encoding="utf-8")
    source = re.sub(r"(?s)<head>.*?</head>|<svg.*?</svg>", "", source).replace("&gt;", ">")
    read = re.sub(r"\s", "", read_pdf_page(PAGES / f"{name}.pdf", 1).text)
    for passage in re.findall(r"(?s)<(?:p|h1|h2|figcaption|td|th)\b[^>]*>(.*?)</(?:p|h1|h2|figcaption|td|th)>", source):
        words = re.sub(r"\s", "", re.sub(r"<[^>]+>", "", passage))
        assert words in read, words
    assert len(PdfReader(PAGES / f"{name}.pdf").pages) == 1
