from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.analysis.documents import ParsedPage
from app.analysis.structure import MaterialSection, section_pages

INDEX_LAYOUT_VERSION = 2


@dataclass(frozen=True, slots=True)
class IndexChunk:
    section_id: str
    page_no: int
    content: str


def chunk_document(
    pages: tuple[ParsedPage, ...],
    sections: tuple[MaterialSection, ...],
    *,
    target_min: int = 500,
    target_max: int = 800,
    overlap: int = 80,
    use_markdown_headings: bool = True,
) -> tuple[IndexChunk, ...]:
    if not 0 <= overlap < target_min <= target_max:
        raise ValueError("Chunk limits must satisfy 0 <= overlap < target_min <= target_max")
    chunks: list[IndexChunk] = []
    for section, source_pages in section_pages(pages, sections, use_markdown_headings=use_markdown_headings):
        for page in source_pages:
            for start, end in _chunk_ranges(
                page.markdown, target_min=target_min, target_max=target_max, overlap=overlap,
            ):
                chunks.append(IndexChunk(section.id, page.page_no, page.markdown[start:end]))
    return tuple(chunks)


def pack_embedding(values: list[float]) -> bytes:
    array = np.asarray(values, dtype="<f4")
    if array.ndim != 1 or not np.isfinite(array).all():
        raise ValueError("Embedding must be a finite one-dimensional vector")
    return array.tobytes()


def unpack_embedding(data: bytes) -> np.ndarray:
    if len(data) % 4:
        raise ValueError("Embedding BLOB length must be divisible by four")
    return np.frombuffer(data, dtype="<f4")


def cosine_similarity(left: bytes, right: bytes) -> float:
    left_vector = unpack_embedding(left)
    right_vector = unpack_embedding(right)
    if left_vector.shape != right_vector.shape:
        raise ValueError("Embedding dimensions do not match")
    denominator = float(np.linalg.norm(left_vector) * np.linalg.norm(right_vector))
    if denominator == 0:
        return 0.0
    return float(np.dot(left_vector, right_vector) / denominator)


def _chunk_ranges(
    text: str,
    *,
    target_min: int,
    target_max: int,
    overlap: int,
) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    start = 0
    while start < len(text):
        hard_end = min(start + target_max, len(text))
        end = hard_end
        if hard_end < len(text):
            search_start = start + target_min
            for delimiter in ("\n\n", "\n", "。", ". ", "；", "; "):
                boundary = text.rfind(delimiter, search_start, hard_end)
                if boundary >= search_start:
                    end = boundary + len(delimiter)
                    break
        ranges.append((start, end))
        if end == len(text):
            break
        start = end - overlap
    return ranges
