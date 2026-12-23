from __future__ import annotations

import asyncio
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.analysis.course_analysis import page_windows
from app.analysis.documents import (
    DocumentBookmark,
    DocumentParser,
    ParsedPage,
    decode_text_bytes,
    validate_upload,
)
from app.analysis.indexing import (
    chunk_document,
    cosine_similarity,
    pack_embedding,
    unpack_embedding,
)
from app.analysis.models import CourseInput, MaterialMetadata
from app.analysis.structure import build_sections, section_pages
from app.api.deps import get_container
from app.services.jobs import get_job


def _text_pdf_bytes() -> bytes:
    buffer = BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): writer._add_object(font)}
            )
        }
    )
    content = DecodedStreamObject()
    content.set_data(
        b"BT /F1 12 Tf 72 720 Td "
        b"(A sufficiently long text layer stays available and renders its original page.) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.write(buffer)
    return buffer.getvalue()


def _blank_pdf_bytes() -> bytes:
    buffer = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=500)
    writer.write(buffer)
    return buffer.getvalue()


def _png_bytes() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (40, 30), "navy").save(buffer, format="PNG")
    return buffer.getvalue()


def test_pdf_parser_keeps_text_and_marks_scan_for_vision(tmp_path: Path) -> None:
    parser = DocumentParser()
    text_pdf = tmp_path / "text.pdf"
    text_pdf.write_bytes(_text_pdf_bytes())
    parsed = parser.parse(text_pdf, page_image_dir=tmp_path / "text-pages")

    assert "sufficiently long" in parsed.pages[0].markdown
    assert parsed.pages[0].quality > 0
    image_path = Path(parsed.pages[0].image_path or "")
    with Image.open(image_path) as image:
        assert max(image.size) <= 1600

    scan_pdf = tmp_path / "scan.pdf"
    scan_pdf.write_bytes(_blank_pdf_bytes())
    scanned = parser.parse(scan_pdf, page_image_dir=tmp_path / "scan-pages")

    assert scanned.needs_vision_pages == (1,)
    assert Path(scanned.pages[0].image_path or "").is_file()


def test_pptx_and_docx_preserve_supported_structure(tmp_path: Path) -> None:
    image_path = tmp_path / "figure.png"
    image_path.write_bytes(_png_bytes())

    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[5])
    slide.shapes.title.text = "Slide title"
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = (
        "Body text that is long enough to avoid a visual-only classification."
    )
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    table.cell(0, 0).text = "A"
    table.cell(0, 1).text = "B"
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = "2"
    slide.shapes.add_picture(str(image_path), Inches(1), Inches(4))
    notes_frame = slide.notes_slide.notes_text_frame
    assert notes_frame is not None
    notes_frame.text = "Speaker note"
    pptx_path = tmp_path / "deck.pptx"
    presentation.save(pptx_path)

    parsed_pptx = DocumentParser().parse(
        pptx_path,
        page_image_dir=tmp_path / "deck-pages",
    )
    markdown = parsed_pptx.pages[0].markdown
    assert "# Slide title" in markdown
    assert "| A | B |" in markdown
    assert "Speaker note" in markdown
    assert Path(parsed_pptx.pages[0].image_path or "").is_file()

    document = Document()
    document.add_heading("Chapter", level=1)
    document.add_paragraph("Paragraph content")
    docx_table = document.add_table(rows=2, cols=2)
    docx_table.cell(0, 0).text = "Key"
    docx_table.cell(0, 1).text = "Value"
    docx_path = tmp_path / "chapter.docx"
    document.save(docx_path)

    parsed_docx = DocumentParser().parse(
        docx_path,
        page_image_dir=tmp_path / "docx-pages",
    )
    assert "# Chapter" in parsed_docx.pages[0].markdown
    assert "Paragraph content" in parsed_docx.pages[0].markdown
    assert "| Key | Value |" in parsed_docx.pages[0].markdown


@pytest.mark.parametrize("encoding", ["gbk", "gb18030"])
def test_text_decoding_accepts_common_chinese_encodings(encoding: str) -> None:
    assert decode_text_bytes("中文资料内容".encode(encoding)) == "中文资料内容"


def test_upload_validation_checks_signatures_and_paths() -> None:
    sample, page_count = validate_upload(
        "page.png",
        _png_bytes(),
        1_000_000,
        5,
    )
    assert sample == ""
    assert page_count == 1
    with pytest.raises(ValueError, match="does not match"):
        validate_upload(
            "page.jpg",
            _png_bytes(),
            1_000_000,
            5,
        )
    with pytest.raises(ValueError, match="safe base name"):
        validate_upload(
            "../page.png",
            _png_bytes(),
            1_000_000,
            5,
        )


def test_image_parser_creates_bounded_protected_jpeg(tmp_path: Path) -> None:
    source = tmp_path / "source.png"
    with Image.new("RGBA", (2400, 1800), (0, 0, 128, 128)) as image:
        image.save(source, format="PNG")

    pages_dir = tmp_path / "protected-pages"
    parsed = DocumentParser().parse(source, page_image_dir=pages_dir)

    page = parsed.pages[0]
    normalized = Path(page.image_path or "")
    assert normalized == (pages_dir / "page-0001.jpg").resolve()
    assert page.needs_vision
    with Image.open(normalized) as image:
        assert image.format == "JPEG"
        assert image.mode == "RGB"
        assert max(image.size) <= 1600


def test_sample_markdown_page_markers_preserve_every_character(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[3]
    parser = DocumentParser()
    samples = (
        (root / "content/sample-course/probability-basics/textbook.md", 9),
        (root / "content/sample-course/history-1911/textbook.md", 3),
    )
    for path, expected_pages in samples:
        original = path.read_text(encoding="utf-8")
        parsed = parser.parse(path, page_image_dir=tmp_path / path.parent.name)
        assert len(parsed.pages) == expected_pages
        assert "".join(page.markdown for page in parsed.pages) == original


def test_sections_are_stable_and_chunks_do_not_drop_long_content() -> None:
    pages = (
        ParsedPage(1, "# Root\n\n## Leaf\n\n" + "甲" * 1900, "text", 1),
    )
    first = build_sections("material", pages)
    second = build_sections("material", pages)
    assert first == second
    assert first[1].parent_id == first[0].id

    chunks = chunk_document(pages, first)
    assert all(len(chunk.content) <= 800 for chunk in chunks)
    reconstructed = chunks[0].content + "".join(chunk.content[80:] for chunk in chunks[1:])
    assert reconstructed == pages[0].markdown

    vector = pack_embedding([3.0, 4.0])
    assert unpack_embedding(vector).tolist() == pytest.approx([3.0, 4.0])
    assert cosine_similarity(vector, vector) == pytest.approx(1.0)


def test_section_fallback_groups_eight_pages() -> None:
    pages = tuple(ParsedPage(index, "plain text", "text", 1) for index in range(1, 10))
    sections = build_sections("material", pages)

    assert [(section.page_start, section.page_end) for section in sections] == [(1, 8), (9, 9)]


def test_shared_section_pages_cover_first_page_and_split_siblings() -> None:
    pages = (
        ParsedPage(1, "# Root\n\nOpening body.\n", "text", 1),
        ParsedPage(2, "Opening continuation.\n\n## First\n\nFirst body.\n\n## Second\n\nSecond body.", "text", 1),
        ParsedPage(3, "Second continuation.", "text", 1),
    )
    sections = build_sections("material", pages)
    expected = [
        ("Root", 1, pages[0].markdown),
        ("Root", 2, "Opening continuation.\n\n"),
        ("First", 2, "## First\n\nFirst body.\n\n"),
        ("Second", 2, "## Second\n\nSecond body."),
        ("Second", 3, pages[2].markdown),
    ]
    titles = {section.id: section.title for section in sections}
    chunks = chunk_document(pages, sections)
    assert [(titles[chunk.section_id], chunk.page_no, chunk.content) for chunk in chunks] == expected
    actual = []
    for section, parts in section_pages(pages, sections):
        source = [{"page_no": part.page_no, "markdown": part.markdown} for part in parts]
        for window in page_windows(source):
            actual.extend((section.title, page["page_no"], page["markdown"]) for page in window)
    assert actual == expected
    assert sections[0].page_start == 1
    assert sections[1].page_start == sections[1].page_end == 2


def test_title_only_page_is_indexed_without_requesting_knowledge_points() -> None:
    title = "<!-- page: 1 -->\n# Root\n"
    body = "<!-- page: 2 -->\n## Leaf\n\nTeaching material."
    pages = (ParsedPage(1, title, "text", 1), ParsedPage(2, body, "text", 1))
    sections = build_sections("material", pages)
    assert [(chunk.page_no, chunk.content) for chunk in chunk_document(pages, sections)] == [
        (1, title), (2, body),
    ]
    root_pages, leaf_pages = [
        [{"page_no": page.page_no, "markdown": page.markdown} for page in parts]
        for _, parts in section_pages(pages, sections)
    ]
    assert list(page_windows(root_pages)) == []
    assert list(page_windows(leaf_pages)) == [leaf_pages]
    assert list(page_windows(root_pages + leaf_pages)) == [root_pages + leaf_pages]


def test_section_end_includes_text_before_heading_on_boundary_page() -> None:
    pages = (
        ParsedPage(1, "# First\n\nOpening.", "text", 1),
        ParsedPage(2, "Continuation.\n\n# Second\n\nNew chapter.", "text", 1),
    )
    sections = build_sections("material", pages)
    assert [(section.page_start, section.page_end) for section in sections] == [(1, 2), (2, 2)]
    assert [(chunk.section_id, chunk.page_no) for chunk in chunk_document(pages, sections)] == [
        (sections[0].id, 1), (sections[0].id, 2), (sections[1].id, 2),
    ]


def test_bookmarks_and_untitled_continuations_keep_physical_pages() -> None:
    pages = (
        ParsedPage(1, "Preface.", "text", 1),
        ParsedPage(2, "One shared printed page.", "text", 1),
        ParsedPage(3, "Continuation.", "text", 1),
        ParsedPage(4, "New chapter.", "text", 1),
    )
    bookmarks = (
        DocumentBookmark("Root", 1, 1), DocumentBookmark("First", 2, 2),
        DocumentBookmark("Second", 2, 2), DocumentBookmark("Third", 4, 2),
    )
    sections = build_sections("material", pages, bookmarks)
    titles = {section.id: section.title for section in sections}
    result = chunk_document(pages, sections, use_markdown_headings=False)
    assert [(titles[chunk.section_id], chunk.page_no, chunk.content) for chunk in result] == [
        ("Root", 1, pages[0].markdown), ("Second", 2, pages[1].markdown),
        ("Second", 3, pages[2].markdown), ("Third", 4, pages[3].markdown),
    ]


def test_legacy_material_is_reindexed_by_normal_analysis_once(isolated_settings, monkeypatch) -> None:
    container = get_container()
    pipeline = container.analysis
    data = pipeline.data
    course = data.create_course(CourseInput(name="Source coverage", goal="Read the whole source."))
    source = b"<!-- page: 1 -->\n# Root\n\nOpening.\n<!-- page: 2 -->\n## Leaf\n\nDetail."
    [stored] = data.store_uploads(course.id, [
        ("book.md", source, MaterialMetadata(role="textbook"), source.decode(), 2),
    ])
    [material] = data.material_rows(course.id)
    asyncio.run(pipeline._parse(material))
    data.set_parse_state(material, "parsed", indexed=True, embedding_model=None)
    monkeypatch.setattr(pipeline, "_parse", None)

    async def analyze(payload):
        job = await container.jobs.submit("parse", payload=payload, space_id=course.id)
        await container.jobs._run(job.id)
        return get_job(container.repository, job.id)

    def chunks():
        with container.repository.connection() as connection:
            return connection.execute(
                "SELECT id, page_no FROM chunks WHERE material_id = ? ORDER BY page_no", (str(stored.id),),
            ).fetchall()

    first = asyncio.run(analyze({
        "parse_only": True, "indexed": True, "extracts": {"outdated": []},
        "revision": [[material["id"], material["updated_at"]]],
    }))
    assert first.status == "completed"
    assert "extracts" not in first.payload
    [current] = data.material_rows(course.id)
    assert current["index_layout_version"] == first.payload["index_layout_version"]
    current_chunks = chunks()
    assert [chunk["page_no"] for chunk in current_chunks] == [1, 2]
    second = asyncio.run(analyze({"parse_only": True}))
    assert second.status == "completed"
    assert [tuple(chunk) for chunk in chunks()] == [tuple(chunk) for chunk in current_chunks]
