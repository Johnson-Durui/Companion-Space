from __future__ import annotations

import re
import warnings
import zipfile
from dataclasses import asdict, dataclass
from functools import lru_cache
from io import BytesIO
from math import ceil
from pathlib import Path
from typing import Any, Literal

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.analysis.pdf_pages import PDFIUM_LOCK
from app.core.errors import CodedValueError
from app.services.material_storage import SUPPORTED_MATERIAL_SUFFIXES


PageSource = Literal["text", "vision", "ocr", "pasted"]
PAGE_MARKER = re.compile(r"(?m)^<!--\s*page:\s*(\d+)\s*-->[^\S\r\n]*(?:\r?\n)?")
MARKDOWN_HEADING = re.compile(r"(?m)^#{1,6}\s+")
MAX_ARCHIVE_MEMBERS = 10_000


@dataclass(frozen=True, slots=True)
class ParsedPage:
    page_no: int
    markdown: str
    source: PageSource
    quality: float
    image_path: str | None = None

    @property
    def needs_vision(self) -> bool:
        return self.quality == 0


@dataclass(frozen=True, slots=True)
class DocumentBookmark:
    title: str
    page_no: int
    level: int


@dataclass(frozen=True, slots=True)
class SlideBullet:
    level: int
    text: str
    bbox: tuple[float, float, float, float] | None = None


@dataclass(frozen=True, slots=True)
class SlideImageAsset:
    rel_path: str
    bbox: tuple[float, float, float, float]
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class SlideElement:
    id: str
    kind: Literal["title", "subtitle", "bullets", "table", "image"]
    text: str
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True, slots=True)
class ParsedSlide:
    slide_no: int
    title: str
    subtitle: str
    layout_kind: Literal["cover", "section", "bullets", "two_column", "visual", "table", "summary"]
    bullets: tuple[SlideBullet, ...] = ()
    tables: tuple[str, ...] = ()
    speaker_notes: str = ""
    images: tuple[SlideImageAsset, ...] = ()
    elements: tuple[SlideElement, ...] = ()
    preview_image_path: str | None = None


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    pages: tuple[ParsedPage, ...]
    bookmarks: tuple[DocumentBookmark, ...] = ()
    slides: tuple[ParsedSlide, ...] = ()

    @property
    def needs_vision_pages(self) -> tuple[int, ...]:
        return tuple(page.page_no for page in self.pages if page.needs_vision)


def decode_text_bytes(data: bytes) -> str:
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        _validate_text_content(text)
        return text
    raise CodedValueError("material_text_unreadable", "Text material encoding is not supported")


def validate_upload(
    filename: str,
    data: bytes,
    file_limit: int,
    max_pdf_pages: int,
) -> tuple[str, int]:
    _validate_filename(filename)
    if not data:
        raise CodedValueError("material_empty", "Material file is empty")
    if len(data) > file_limit:
        raise CodedValueError("material_too_large", "Document exceeds configured size limit", status_code=413)

    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_MATERIAL_SUFFIXES:
        raise CodedValueError("material_type_unsupported", "Document type is not supported")
    if suffix == ".pdf":
        return _validate_pdf(data, max_pdf_pages=max_pdf_pages)
    elif suffix in {".pptx", ".docx"}:
        _validate_office_archive(data, suffix=suffix, max_size=file_limit)
        return _office_upload_sample(data, suffix=suffix)
    elif suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        _validate_image(data, expected_suffix=suffix)
        return "", 1
    text = decode_text_bytes(data)
    pages = _split_virtual_pages(text)
    return text[:500], max(1, len(pages))


class DocumentParser:
    def __init__(
        self,
        *,
        max_pdf_pages: int = 500,
        max_extracted_text_chars: int = 2_000_000,
    ) -> None:
        self.max_pdf_pages = max_pdf_pages
        self.max_extracted_text_chars = max_extracted_text_chars

    def parse(
        self,
        path: Path,
        *,
        page_image_dir: Path,
        filename: str | None = None,
    ) -> ParsedDocument:
        suffix = Path(filename or path.name).suffix.lower()
        page_image_dir.mkdir(parents=True, exist_ok=True)
        if suffix == ".pdf":
            return self._parse_pdf(path, page_image_dir)
        if suffix == ".pptx":
            return self._parse_pptx(path, page_image_dir)
        if suffix == ".docx":
            return self._parse_docx(path)
        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            image_path = page_image_dir / "page-0001.jpg"
            _normalize_image(path, image_path)
            return ParsedDocument(
                pages=(
                    ParsedPage(
                        page_no=1,
                        markdown="",
                        source="text",
                        quality=0,
                        image_path=str(image_path.resolve()),
                    ),
                )
            )
        if suffix in {".md", ".txt"}:
            text = decode_text_bytes(path.read_bytes())
            self._ensure_text_limit(text)
            return ParsedDocument(pages=tuple(_split_virtual_pages(text)))
        raise ValueError(f"Unsupported document type: {suffix}")

    def _parse_pdf(self, path: Path, page_image_dir: Path) -> ParsedDocument:
        try:
            reader = PdfReader(str(path), strict=False)
            if reader.is_encrypted:
                raise ValueError("Encrypted PDFs are not supported")
            page_count = len(reader.pages)
        except (OSError, PdfReadError) as exc:
            raise ValueError("PDF file is damaged or unsupported") from exc
        if page_count > self.max_pdf_pages:
            raise ValueError(f"PDF exceeds {self.max_pdf_pages} page limit")

        markdown_pages = [
            _normalize_extracted_text(page.extract_text() or "") for page in reader.pages
        ]
        self._ensure_text_limit("".join(markdown_pages))

        parsed_pages: list[ParsedPage] = []
        with PDFIUM_LOCK, pdfium.PdfDocument(path) as document:
            if len(document) != page_count:
                raise ValueError("PDF render page count does not match text layer")
            for index, markdown in enumerate(markdown_pages):
                image_path = page_image_dir / f"page-{index + 1:04d}.jpg"
                _render_pdf_page(document[index], image_path)
                quality = _text_quality(markdown)
                parsed_pages.append(
                    ParsedPage(
                        page_no=index + 1,
                        markdown=markdown,
                        source="text",
                        quality=quality,
                        image_path=str(image_path.resolve()),
                    )
                )
        return ParsedDocument(
            pages=tuple(parsed_pages),
            bookmarks=tuple(_read_pdf_bookmarks(reader)),
        )

    def _parse_pptx(self, path: Path, page_image_dir: Path) -> ParsedDocument:
        from pptx import Presentation
        from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER

        presentation = Presentation(path)
        slide_w = max(1, int(presentation.slide_width or 9_144_000))
        slide_h = max(1, int(presentation.slide_height or 6_858_000))
        total_slides = len(presentation.slides)
        pages: list[ParsedPage] = []
        slides: list[ParsedSlide] = []
        total_chars = 0

        placeholder_subtitle_types = {
            getattr(PP_PLACEHOLDER, "SUBTITLE", None),
            getattr(PP_PLACEHOLDER, "VERTICAL_SUBTITLE", None),
        } - {None}

        for page_no, slide in enumerate(presentation.slides, start=1):
            blocks: list[str] = []
            bullets: list[SlideBullet] = []
            tables: list[str] = []
            images: list[SlideImageAsset] = []
            raw_pictures: list[tuple[Path, tuple[float, float, float, float]]] = []
            elements: list[SlideElement] = []

            title_shape = slide.shapes.title
            title_id = title_shape.shape_id if title_shape is not None else None
            slide_title = ""
            slide_subtitle = ""
            pic_counter = 0
            elem_counter = 0

            for shape, bbox in _iter_pptx_shapes_with_bbox(slide.shapes, slide_w, slide_h):
                elem_counter += 1
                elem_id = f"s{page_no}_e{elem_counter}"
                is_title = title_id is not None and getattr(shape, "shape_id", None) == title_id
                is_subtitle = False
                if not is_title and getattr(shape, "is_placeholder", False):
                    try:
                        ph_type = shape.placeholder_format.type
                        is_subtitle = ph_type in placeholder_subtitle_types
                    except Exception:
                        is_subtitle = False

                if getattr(shape, "has_text_frame", False):
                    para_entries: list[tuple[int, str]] = []
                    for paragraph in shape.text_frame.paragraphs:
                        cleaned = _normalize_extracted_text(paragraph.text or "")
                        if cleaned:
                            level = max(0, min(4, int(getattr(paragraph, "level", 0) or 0)))
                            para_entries.append((level, cleaned))
                    if para_entries:
                        joined = "\n".join(text for _, text in para_entries)
                        if is_title and not slide_title:
                            slide_title = " ".join(text for _, text in para_entries)
                            blocks.append(f"# {slide_title}")
                            elements.append(SlideElement(elem_id, "title", slide_title, bbox))
                        elif is_subtitle and not slide_subtitle:
                            slide_subtitle = joined
                            blocks.append(joined)
                            elements.append(SlideElement(elem_id, "subtitle", slide_subtitle, bbox))
                        elif not slide_title and page_no >= 1 and bbox[1] < 0.22 and len(para_entries) == 1 and len(joined) <= 90:
                            slide_title = joined
                            blocks.append(f"# {slide_title}")
                            elements.append(SlideElement(elem_id, "title", slide_title, bbox))
                        else:
                            md_lines = [
                                f"{'  ' * lvl}- {txt}" if len(para_entries) > 1 or lvl > 0 else txt
                                for lvl, txt in para_entries
                            ]
                            blocks.append("\n".join(md_lines))
                            for lvl, txt in para_entries:
                                bullets.append(SlideBullet(level=lvl, text=txt, bbox=bbox))
                            elements.append(SlideElement(elem_id, "bullets", joined, bbox))

                if getattr(shape, "has_table", False):
                    md_table = _table_to_markdown(shape.table.rows)
                    if md_table:
                        blocks.append(md_table)
                        tables.append(md_table)
                        elements.append(SlideElement(elem_id, "table", md_table, bbox))

                if getattr(shape, "shape_type", None) == MSO_SHAPE_TYPE.PICTURE:
                    pic_counter += 1
                    asset_name = f"page-{page_no:04d}-image-{pic_counter:02d}.jpg"
                    asset_path = page_image_dir / asset_name
                    try:
                        img_w, img_h = _normalize_image_bytes_with_size(shape.image.blob, asset_path)
                    except Exception:
                        continue
                    images.append(SlideImageAsset(rel_path=asset_name, bbox=bbox, width=img_w, height=img_h))
                    raw_pictures.append((asset_path, bbox))
                    elements.append(SlideElement(elem_id, "image", asset_name, bbox))

            speaker_notes = ""
            if slide.has_notes_slide:
                notes_frame = slide.notes_slide.notes_text_frame
                if notes_frame is not None:
                    notes = _normalize_extracted_text(notes_frame.text or "")
                    if notes:
                        speaker_notes = notes
                        blocks.append(f"## Notes\n\n{notes}")

            has_digital_text = bool(slide_title or slide_subtitle or bullets or tables or speaker_notes)
            markdown = "\n\n".join(blocks)
            if not has_digital_text and not raw_pictures:
                slide_title = f"Slide {page_no}"
                markdown = f"# {slide_title}"
                has_digital_text = True

            total_chars += len(markdown)
            layout_kind = _classify_slide_layout(
                page_no=page_no,
                total_slides=total_slides,
                title=slide_title,
                subtitle=slide_subtitle,
                bullets=bullets,
                tables=tables,
                images=images,
                elements=elements,
            )

            preview_path = page_image_dir / f"page-{page_no:04d}.jpg"
            _render_pptx_slide_preview(
                destination=preview_path,
                slide_w=slide_w,
                slide_h=slide_h,
                page_no=page_no,
                total_slides=total_slides,
                title=slide_title,
                subtitle=slide_subtitle,
                bullets=bullets,
                tables=tables,
                pictures=raw_pictures,
            )

            quality = _text_quality(markdown, minimum_chars=1) if has_digital_text else 0.0
            resolved_preview = str(preview_path.resolve())
            pages.append(
                ParsedPage(
                    page_no=page_no,
                    markdown=markdown,
                    source="text",
                    quality=quality,
                    image_path=resolved_preview,
                )
            )
            slides.append(
                ParsedSlide(
                    slide_no=page_no,
                    title=slide_title or f"Slide {page_no}",
                    subtitle=slide_subtitle,
                    layout_kind=layout_kind,
                    bullets=tuple(bullets),
                    tables=tuple(tables),
                    speaker_notes=speaker_notes,
                    images=tuple(images),
                    elements=tuple(elements),
                    preview_image_path=resolved_preview,
                )
            )
        self._ensure_text_limit_by_count(total_chars)
        return ParsedDocument(pages=tuple(pages), slides=tuple(slides))

    def _parse_docx(self, path: Path) -> ParsedDocument:
        from docx import Document
        from docx.table import Table

        document = Document(path)
        blocks: list[str] = []
        for item in document.iter_inner_content():
            if isinstance(item, Table):
                blocks.append(_table_to_markdown(item.rows))
                continue
            text = item.text
            if not text:
                continue
            style_name = item.style.name if item.style is not None else ""
            match = re.fullmatch(r"Heading\s+([1-6])", style_name)
            blocks.append(f"{'#' * int(match.group(1))} {text}" if match else text)
        markdown = "\n\n".join(blocks)
        self._ensure_text_limit(markdown)
        return ParsedDocument(pages=tuple(_split_virtual_pages(markdown)))

    def _ensure_text_limit(self, text: str) -> None:
        self._ensure_text_limit_by_count(len(text))

    def _ensure_text_limit_by_count(self, count: int) -> None:
        if count > self.max_extracted_text_chars:
            raise ValueError("Material extracted text exceeds safety limit")


def _validate_filename(filename: str) -> None:
    if (
        not filename
        or len(filename) > 255
        or Path(filename).name != filename
        or "/" in filename
        or "\\" in filename
        or "\x00" in filename
        or any(ord(character) < 32 or ord(character) == 127 for character in filename)
    ):
        raise ValueError("Material filename must be a safe base name")


def _validate_pdf(data: bytes, *, max_pdf_pages: int) -> tuple[str, int]:
    if not data.startswith(b"%PDF-"):
        raise CodedValueError("material_damaged", "PDF signature does not match the file extension")
    try:
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise CodedValueError("material_pdf_locked", "Encrypted PDFs are not supported")
        page_count = len(reader.pages)
    except ValueError:
        raise
    except Exception as exc:
        raise CodedValueError("material_damaged", "PDF file is damaged or unsupported") from exc
    if page_count > max_pdf_pages:
        raise CodedValueError("material_too_long", f"PDF exceeds {max_pdf_pages} page limit")
    first_page = _normalize_extracted_text(reader.pages[0].extract_text() or "")
    return first_page[:500], page_count


def _validate_office_archive(data: bytes, *, suffix: str, max_size: int) -> None:
    expected_member = "ppt/presentation.xml" if suffix == ".pptx" else "word/document.xml"
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            names = {member.filename for member in members}
            if expected_member not in names or "[Content_Types].xml" not in names:
                raise CodedValueError("material_damaged", "Office document content does not match its extension")
            if len(members) > MAX_ARCHIVE_MEMBERS:
                raise CodedValueError("material_damaged", "Office document contains too many files")
            if any(_unsafe_archive_name(member.filename) for member in members):
                raise CodedValueError("material_damaged", "Office document contains an unsafe path")
            if sum(member.file_size for member in members) > max_size * 8:
                raise CodedValueError("material_damaged", "Office document expands beyond the safety limit")
    except (zipfile.BadZipFile, OSError) as exc:
        raise CodedValueError("material_damaged", "Office document is damaged or unsupported") from exc


def _unsafe_archive_name(name: str) -> bool:
    path = Path(name.replace("\\", "/"))
    return path.is_absolute() or ".." in path.parts or "\x00" in name


def _validate_image(data: bytes, *, expected_suffix: str) -> None:
    expected_formats = {
        ".jpeg": "JPEG",
        ".jpg": "JPEG",
        ".png": "PNG",
        ".webp": "WEBP",
    }
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                if image.format != expected_formats[expected_suffix]:
                    raise CodedValueError("material_damaged", "Image content does not match its extension")
                image.verify()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise CodedValueError("material_image_too_large", "Image dimensions exceed the safety limit") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise CodedValueError("material_damaged", "Image is damaged or unsupported") from exc


def _office_upload_sample(data: bytes, *, suffix: str) -> tuple[str, int]:
    if suffix == ".pptx":
        from pptx import Presentation

        presentation = Presentation(BytesIO(data))
        first_slide = presentation.slides[0] if presentation.slides else None
        texts = (
            [shape.text for shape in first_slide.shapes if shape.has_text_frame and shape.text]
            if first_slide is not None
            else []
        )
        return "\n".join(texts)[:500], len(presentation.slides)

    from docx import Document
    from docx.table import Table

    document = Document(BytesIO(data))
    sample_blocks: list[str] = []
    sample_length = 0
    text_length = 0
    for item in document.iter_inner_content():
        text = (
            "\n".join(cell.text for row in item.rows for cell in row.cells)
            if isinstance(item, Table)
            else item.text
        )
        if text:
            text_length += len(text)
            if sample_length < 500:
                sample_blocks.append(text)
                sample_length += len(text)
    return "\n".join(sample_blocks)[:500], max(1, ceil(max(text_length, 1) / 6_000))


def _validate_text_content(text: str) -> None:
    if not text.strip():
        raise CodedValueError("material_empty", "Text material is empty")
    if "\x00" in text:
        raise CodedValueError("material_text_unreadable", "Text material contains binary data")
    control_count = sum(
        ord(character) < 32 and character not in {"\n", "\r", "\t"}
        for character in text
    )
    if control_count > max(2, len(text) // 100):
        raise CodedValueError("material_text_unreadable", "Text material contains binary data")


def _normalize_extracted_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _text_quality(text: str, *, minimum_chars: int = 50) -> float:
    if not text.strip():
        return 0
    effective = sum(
        character.isalnum() or "\u4e00" <= character <= "\u9fff" for character in text
    )
    if effective < minimum_chars:
        return 0
    non_space = [character for character in text if not character.isspace()]
    corrupt = sum(character == "\ufffd" or ord(character) < 32 for character in non_space)
    corrupt_ratio = corrupt / max(len(non_space), 1)
    if corrupt_ratio > 0.3:
        return 0
    return round(max(0.01, 1 - corrupt_ratio), 4)


def _render_pdf_page(page, path: Path) -> None:
    longest_side = max(page.get_width(), page.get_height())
    scale = 1600 / longest_side if longest_side else 1
    bitmap = page.render(scale=scale, fill_color=(255, 255, 255, 255))
    try:
        image = bitmap.to_pil().convert("RGB")
        image.save(path, format="JPEG", quality=85, optimize=True)
    finally:
        bitmap.close()


def _normalize_image(source: Path, destination: Path) -> None:
    with Image.open(source) as raw_image:
        _save_normalized_image(raw_image, destination)


def _normalize_image_bytes(data: bytes, destination: Path) -> None:
    _normalize_image_bytes_with_size(data, destination)


def _normalize_image_bytes_with_size(data: bytes, destination: Path) -> tuple[int, int]:
    with Image.open(BytesIO(data)) as raw_image:
        return _save_normalized_image(raw_image, destination)


def _save_normalized_image(raw_image: Image.Image, destination: Path) -> tuple[int, int]:
    image = ImageOps.exif_transpose(raw_image)
    image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    if image.mode not in {"RGB", "L"}:
        background = Image.new("RGB", image.size, "white")
        if "A" in image.getbands():
            background.paste(image, mask=image.getchannel("A"))
        else:
            background.paste(image)
        image = background
    elif image.mode == "L":
        image = image.convert("RGB")
    image.save(destination, format="JPEG", quality=85, optimize=True)
    return image.size


def _read_pdf_bookmarks(reader: PdfReader) -> list[DocumentBookmark]:
    bookmarks: list[DocumentBookmark] = []

    def visit(items, level: int) -> None:
        for item in items:
            if isinstance(item, list):
                visit(item, level + 1)
                continue
            try:
                page_no = reader.get_destination_page_number(item) + 1
            except Exception:
                continue
            title = str(getattr(item, "title", "")).strip()
            if title:
                bookmarks.append(DocumentBookmark(title=title, page_no=page_no, level=level))

    visit(reader.outline, 1)
    return bookmarks


def _split_virtual_pages(text: str, *, target_chars: int = 6_000) -> list[ParsedPage]:
    markers = list(PAGE_MARKER.finditer(text))
    if markers:
        pages: list[ParsedPage] = []
        for index, marker in enumerate(markers):
            start = 0 if index == 0 else marker.start()
            end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
            page_no = int(marker.group(1))
            markdown = text[start:end]
            pages.append(
                ParsedPage(
                    page_no,
                    markdown,
                    "text",
                    _text_quality(markdown, minimum_chars=0),
                )
            )
        return pages

    starts = [0]
    for match in MARKDOWN_HEADING.finditer(text):
        if match.start() and match.start() - starts[-1] >= target_chars // 2:
            starts.append(match.start())
    starts = _add_fixed_page_starts(text, starts, target_chars)
    return [
        ParsedPage(
            page_no=index + 1,
            markdown=text[start:end],
            source="text",
            quality=_text_quality(text[start:end], minimum_chars=0),
        )
        for index, (start, end) in enumerate(zip(starts, [*starts[1:], len(text)]))
        if end > start
    ]


def _add_fixed_page_starts(text: str, starts: list[int], target_chars: int) -> list[int]:
    result: list[int] = []
    boundaries = [*starts, len(text)]
    for start, end in zip(boundaries, boundaries[1:]):
        cursor = start
        result.append(cursor)
        while end - cursor > target_chars:
            split = text.rfind("\n\n", cursor + target_chars // 2, cursor + target_chars)
            if split <= cursor:
                split = cursor + target_chars
            cursor = split
            result.append(cursor)
    return sorted(set(result))


def _table_to_markdown(rows) -> str:
    values = [[cell.text.strip().replace("\n", "<br>") for cell in row.cells] for row in rows]
    if not values:
        return ""
    width = max(len(row) for row in values)
    padded = [row + [""] * (width - len(row)) for row in values]
    lines = ["| " + " | ".join(row) + " |" for row in padded]
    lines.insert(1, "| " + " | ".join("---" for _ in range(width)) + " |")
    return "\n".join(lines)


def _clamp01(value: float) -> float:
    return round(max(0.0, min(1.0, value)), 4)


def _shape_bbox(shape, slide_w: int, slide_h: int) -> tuple[float, float, float, float]:
    try:
        left = float(shape.left or 0) / slide_w
        top = float(shape.top or 0) / slide_h
        width = max(0.02, float(shape.width or 0) / slide_w)
        height = max(0.02, float(shape.height or 0) / slide_h)
    except Exception:
        return (0.05, 0.1, 0.95, 0.9)
    x0 = _clamp01(left)
    y0 = _clamp01(top)
    x1 = _clamp01(max(x0 + 0.02, left + width))
    y1 = _clamp01(max(y0 + 0.02, top + height))
    return (x0, y0, x1, y1)


def _iter_pptx_shapes_with_bbox(shapes, slide_w: int, slide_h: int, depth: int = 0):
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    for shape in shapes:
        bbox = _shape_bbox(shape, slide_w, slide_h)
        if getattr(shape, "shape_type", None) == MSO_SHAPE_TYPE.GROUP and depth < 5:
            child_shapes = getattr(shape, "shapes", None)
            if child_shapes is not None:
                yield from _iter_pptx_shapes_with_bbox(child_shapes, slide_w, slide_h, depth + 1)
                continue
        yield shape, bbox


def _classify_slide_layout(
    *,
    page_no: int,
    total_slides: int,
    title: str,
    subtitle: str,
    bullets: list[SlideBullet],
    tables: list[str],
    images: list[SlideImageAsset],
    elements: list[SlideElement],
) -> Literal["cover", "section", "bullets", "two_column", "visual", "table", "summary"]:
    if page_no == 1 and len(bullets) <= 2 and not tables:
        return "cover"
    if not bullets and not tables and not images and (title or subtitle):
        return "section"
    if tables and len(bullets) <= 2:
        return "table"
    if images:
        max_img_area = max((img.bbox[2] - img.bbox[0]) * (img.bbox[3] - img.bbox[1]) for img in images)
        if max_img_area >= 0.25 or len(bullets) <= 2:
            return "visual"
    body_elems = [el for el in elements if el.kind in {"bullets", "table", "image"}]
    left_cols = [el for el in body_elems if (el.bbox[0] + el.bbox[2]) / 2 < 0.48]
    right_cols = [el for el in body_elems if (el.bbox[0] + el.bbox[2]) / 2 > 0.52]
    if left_cols and right_cols:
        return "two_column"
    if total_slides >= 3 and page_no == total_slides and len(bullets) >= 2:
        return "summary"
    return "bullets"


@lru_cache(maxsize=8)
def _load_slide_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/System/Library/Fonts/PingFang.ttc",
    )
    for candidate in candidates:
        font_path = Path(candidate)
        if font_path.is_file():
            try:
                return ImageFont.truetype(str(font_path), size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_preview_text(text: str, max_chars: int) -> list[str]:
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    lines: list[str] = []
    cursor = 0
    while cursor < len(cleaned) and len(lines) < 3:
        lines.append(cleaned[cursor : cursor + max_chars])
        cursor += max_chars
    if cursor < len(cleaned) and lines:
        lines[-1] = lines[-1][:-1] + "..."
    return lines


def _render_pptx_slide_preview(
    *,
    destination: Path,
    slide_w: int,
    slide_h: int,
    page_no: int,
    total_slides: int,
    title: str,
    subtitle: str,
    bullets: list[SlideBullet],
    tables: list[str],
    pictures: list[tuple[Path, tuple[float, float, float, float]]],
) -> None:
    canvas_w = 1280
    aspect = max(0.5, min(0.85, slide_h / max(1, slide_w)))
    canvas_h = int(round(canvas_w * aspect))
    has_text = bool(title or subtitle or bullets or tables)

    # Pure visual/scanned slide: preserve full-fidelity picture(s) cleanly for VLM & viewer
    if not has_text and len(pictures) == 1:
        pic_path, bbox = pictures[0]
        area = (bbox[2] - bbox[0]) * (bbox[3] - bbox[1])
        if area >= 0.45 and pic_path.is_file():
            _normalize_image(pic_path, destination)
            return

    canvas = Image.new("RGB", (canvas_w, canvas_h), (251, 249, 243))
    draw = ImageDraw.Draw(canvas)

    # Top accent bar + subtle frame
    draw.rectangle((0, 0, canvas_w, 12), fill=(52, 102, 170))
    draw.rectangle((1, 12, canvas_w - 2, canvas_h - 2), outline=(224, 218, 204), width=2)

    title_font = _load_slide_font(38)
    sub_font = _load_slide_font(24)
    body_font = _load_slide_font(24)
    badge_font = _load_slide_font(18)

    # Slide counter badge
    badge_text = f"{page_no} / {max(page_no, total_slides)}"
    draw.rounded_rectangle((canvas_w - 132, 26, canvas_w - 34, 62), radius=14, fill=(237, 233, 222))
    draw.text((canvas_w - 114, 33), badge_text, fill=(88, 96, 108), font=badge_font)

    has_right_pic = bool(pictures and has_text)
    text_max_x = int(canvas_w * 0.56) if has_right_pic else canvas_w - 64
    max_chars = 24 if has_right_pic else 42

    y_cursor = 40
    heading = title or f"Slide {page_no}"
    for line in _wrap_preview_text(heading, max(16, max_chars - 8))[:2]:
        draw.text((54, y_cursor), line, fill=(28, 34, 43), font=title_font)
        y_cursor += 48

    if subtitle and y_cursor < canvas_h - 90:
        for line in _wrap_preview_text(subtitle, max_chars)[:2]:
            draw.text((54, y_cursor), line, fill=(92, 100, 112), font=sub_font)
            y_cursor += 34

    draw.line((54, y_cursor + 6, text_max_x, y_cursor + 6), fill=(225, 220, 206), width=2)
    y_cursor += 24

    for bullet in bullets[:8]:
        if y_cursor > canvas_h - 56:
            break
        indent = 54 + bullet.level * 28
        draw.ellipse((indent, y_cursor + 10, indent + 9, y_cursor + 19), fill=(52, 102, 170))
        wrapped = _wrap_preview_text(bullet.text, max(14, max_chars - bullet.level * 2))
        for idx, line in enumerate(wrapped[:2]):
            draw.text((indent + 20, y_cursor), line, fill=(44, 51, 61), font=body_font)
            y_cursor += 34
            if idx == 0 and y_cursor > canvas_h - 48:
                break
        y_cursor += 6

    if tables and y_cursor < canvas_h - 70:
        for raw_row in tables[0].splitlines()[:4]:
            if raw_row.startswith("| ---"):
                continue
            row_clean = raw_row.strip("| ").replace(" | ", "   ")
            for line in _wrap_preview_text(row_clean, max_chars)[:1]:
                draw.rounded_rectangle((54, y_cursor, text_max_x, y_cursor + 32), radius=6, fill=(242, 238, 228))
                draw.text((66, y_cursor + 4), line, fill=(44, 51, 61), font=sub_font)
                y_cursor += 38

    # Composite embedded pictures either in right-hand visual column or original bbox
    if pictures:
        for idx, (pic_path, bbox) in enumerate(pictures[:3]):
            if not pic_path.is_file():
                continue
            try:
                with Image.open(pic_path) as pic:
                    rgb = pic.convert("RGB")
                    if has_text:
                        slot_x0 = int(canvas_w * 0.59)
                        slot_w = canvas_w - slot_x0 - 44
                        slot_h = max(120, (canvas_h - 140) // min(3, len(pictures)))
                        slot_y0 = 88 + idx * (slot_h + 12)
                    else:
                        slot_x0 = int(bbox[0] * canvas_w)
                        slot_y0 = int(bbox[1] * canvas_h)
                        slot_w = max(80, int((bbox[2] - bbox[0]) * canvas_w))
                        slot_h = max(80, int((bbox[3] - bbox[1]) * canvas_h))
                    rgb.thumbnail((slot_w, slot_h), Image.Resampling.LANCZOS)
                    paste_x = slot_x0 + max(0, (slot_w - rgb.width) // 2)
                    paste_y = slot_y0 + max(0, (slot_h - rgb.height) // 2)
                    draw.rounded_rectangle(
                        (paste_x - 4, paste_y - 4, paste_x + rgb.width + 4, paste_y + rgb.height + 4),
                        radius=8,
                        outline=(214, 208, 194),
                        fill=(255, 255, 255),
                    )
                    canvas.paste(rgb, (paste_x, paste_y))
            except Exception:
                continue

    canvas.save(destination, format="JPEG", quality=85, optimize=True)


def parsed_slide_to_dict(slide: ParsedSlide) -> dict[str, Any]:
    data = asdict(slide)
    data["bullets"] = [
        {
            "level": item["level"],
            "text": item["text"],
            **({"bbox": list(item["bbox"])} if item.get("bbox") else {}),
        }
        for item in data.get("bullets", ())
    ]
    data["images"] = [
        {
            "rel_path": img["rel_path"],
            "bbox": list(img["bbox"]),
            "width": img["width"],
            "height": img["height"],
        }
        for img in data.get("images", ())
    ]
    data["elements"] = [
        {
            "id": el["id"],
            "kind": el["kind"],
            "text": el["text"],
            "bbox": list(el["bbox"]),
        }
        for el in data.get("elements", ())
    ]
    return data


def extract_slides_from_pages(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Derive structured slide specs from PDF/markdown pages when no native PPTX XML exists."""
    total = len(pages)
    extracted: list[dict[str, Any]] = []
    for idx, page in enumerate(pages, start=1):
        page_no = int(page.get("page_no") or idx)
        raw_md = str(page.get("markdown") or "").strip()
        lines = [line.strip() for line in raw_md.splitlines() if line.strip()]
        title = ""
        subtitle = ""
        bullets: list[dict[str, Any]] = []
        tables: list[str] = []
        notes_lines: list[str] = []
        in_notes = False
        table_buf: list[str] = []

        for line in lines:
            if re.match(r"^##\s+Notes\b", line, re.IGNORECASE):
                in_notes = True
                continue
            if in_notes:
                notes_lines.append(line)
                continue
            if line.startswith("|") and line.endswith("|"):
                table_buf.append(line)
                continue
            if table_buf:
                tables.append("\n".join(table_buf))
                table_buf = []
            heading_match = re.match(r"^(#{1,3})\s+(.+)$", line)
            if heading_match and not title:
                title = heading_match.group(2).strip()[:120]
                continue
            bullet_match = re.match(r"^[-*•]\s+(.+)$", line)
            if bullet_match:
                bullets.append({"level": 0, "text": bullet_match.group(1).strip()})
            elif not title and len(line) <= 80:
                title = line
            elif not subtitle and page_no == 1 and len(bullets) == 0 and len(line) <= 120:
                subtitle = line
            else:
                bullets.append({"level": 0, "text": line[:280]})

        if table_buf:
            tables.append("\n".join(table_buf))

        has_img = bool(page.get("image_path") or page.get("has_image"))
        if page_no == 1 and len(bullets) <= 2 and not tables:
            layout_kind = "cover"
        elif tables and len(bullets) <= 2:
            layout_kind = "table"
        elif has_img and len(bullets) <= 3:
            layout_kind = "visual"
        elif total >= 3 and page_no == total:
            layout_kind = "summary"
        else:
            layout_kind = "bullets"

        extracted.append(
            {
                "slide_no": page_no,
                "title": title or f"Slide {page_no}",
                "subtitle": subtitle,
                "layout_kind": layout_kind,
                "bullets": bullets[:10],
                "tables": tables[:2],
                "speaker_notes": "\n".join(notes_lines),
                "images": [],
                "elements": [],
                "has_page_image": has_img,
            }
        )
    return extracted
