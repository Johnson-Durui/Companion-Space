from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
import uuid
from collections import defaultdict
from collections.abc import Callable
from copy import deepcopy
from functools import lru_cache
from typing import TypeVar

import numpy as np
from app.analysis.explicit_exam import parse_explicit_exam
from app.core.config import APP_ROOT
from app.llm.errors import LLMOutputError
from app.llm.gateway import LLMGateway
from app.llm.prompts import data_block
from app.llm.tagged import Node, parse_blocks
from app.llm.tagged_grammar import (
    COURSE_BRIEF_GRAMMAR,
    SOURCE_SUPPORT_GRAMMAR,
    LocalTaggedVariant,
    diagnostic_generate_grammar,
    exam_segment_grammar,
    kp_reduce_grammar,
    source_selection_grammar,
)
from app.providers.errors import ProviderError
from app.rag.embeddings import extract_terms

logger = logging.getLogger(__name__)
_KP_KINDS = {"concept", "theorem", "formula", "method", "skill", "fact"}
_IMPORTANCE = {"core": 3, "important": 2, "peripheral": 1}
_ITEM_TYPES = {"choice", "multi", "numeric", "blank", "short", "proof", "essay", "steps", "explain"}
_NAMESPACE = uuid.NAMESPACE_URL
_SUMMARY_LIMIT = 150
# What models write instead of the given words.
_KINDS_MEANT = {
    "definition": "concept", "principle": "concept", "idea": "concept", "law": "theorem", "lemma": "theorem",
    "rule": "theorem", "property": "theorem", "equation": "formula", "procedure": "method", "algorithm": "method",
    "technique": "method",
}
_IMPORTANCE_MEANT = {
    "high": "core", "key": "core", "essential": "core", "medium": "important", "normal": "important",
    "low": "peripheral", "minor": "peripheral",
}
_DIFFICULTY_MEANT = {"easy": 1, "basic": 1, "medium": 2, "hard": 3, "difficult": 3, "advanced": 3}
_ITEM_TYPES_MEANT = {
    "single": "choice", "single choice": "choice", "single_choice": "choice", "multiple choice": "choice",
    "multiple_choice": "choice", "multiple": "multi", "multi_choice": "multi", "multi_select": "multi",
    "fill": "blank", "fill_in": "blank", "fill_blank": "blank", "fill_in_the_blank": "blank", "calculation": "numeric",
}
T = TypeVar("T")
_GROUNDED_KP_FIELDS = {"name", "kind", "importance", "difficulty", "source"}


def normalize_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def _text(node: Node, tag: str, *, required: bool = True) -> str:
    values = node.many(tag)
    if not values:
        if required:
            raise ValueError(f"Expected <{tag}> in <{node.tag}>.")
        return ""
    if len(values) != 1:
        raise ValueError(f"Expected one <{tag}> in <{node.tag}>.")
    return values[0].text.strip()


def _optional(node: Node, tag: str) -> str:
    return "; ".join(text for child in node.many(tag) if (text := child.text.strip()))


def _root_nodes(raw: str, tag: str) -> list[Node]:
    opening = len(re.findall(rf"<{re.escape(tag)}(?:\s[^<>]*)?>", raw))
    closing = raw.count(f"</{tag}>")
    if opening != closing:
        raise ValueError(f"Unfinished <{tag}> block.")
    return [node for node in parse_blocks(raw) if node.tag == tag]


def _strict_once(read: Callable[[str, bool], T]) -> Callable[[str], T]:
    """Refuse an incomplete reply once, so that the model is asked again; then take what is usable of the next one."""
    strict = True

    def parse(raw: str) -> T:
        nonlocal strict
        asked_before, strict = not strict, False
        return read(raw, not asked_before)

    return parse


def _read_each(nodes: list[Node], read: Callable[[Node], T], *, strict: bool) -> tuple[list[T], bool]:
    """Read every block on its own, so that one that cannot be used does not take the others with it."""
    results, problems = [], []
    for node in nodes:
        try:
            results.append(read(node))
        except ValueError as error:
            problems.append(error)
    if problems and (strict or not results):
        raise problems[0]
    return results, not problems


def _word(value: str, allowed: object, meant: dict[str, str], otherwise: str) -> str:
    word = value.strip().casefold()
    return word if word in allowed else meant.get(word, otherwise)


def _difficulty(value: str) -> int:
    number = re.search(r"\d+", value)
    return min(3, max(1, int(number[0]))) if number else _DIFFICULTY_MEANT.get(value.strip().casefold(), 2)


def _stable_id(*parts: object) -> str:
    return uuid.uuid5(_NAMESPACE, "/".join(str(part) for part in parts)).hex


def _json_block(name: str, value: object) -> str:
    return data_block(name, json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _cited_pages(value: str, supplied: set[int]) -> list[int]:
    """The cited pages among those that the model was given. "3-5" means three pages."""
    ranges = [(int(first), int(last or first)) for first, last in re.findall(r"(\d+)(?:\s*[-–—~]\s*(\d+))?", value)]
    return sorted(page for page in supplied if any(first <= page <= last for first, last in ranges))


def _points(value: str) -> float | None:
    """The one positive number in a text such as "5" or "5 points"; anything else is not a score."""
    number = re.fullmatch(r"\D*?(-?\d+(?:\.\d+)?)\D*", value.strip())
    return float(number[1]) if number and 0 < float(number[1]) < math.inf else None


@lru_cache(maxsize=1)
def _excerpt_labels() -> dict[str, str]:
    locale = APP_ROOT / "services/api/app/i18n/zh-CN.json"
    return json.loads(locale.read_text(encoding="utf-8"))


def _parse_kps(
    raw: str, strict: bool = True, *, material_id: str, unit_id: str, pages: list[dict],
    excerpts: dict[str, tuple[int, str]] | None = None,
) -> dict:
    supplied = {int(page["page_no"]) for page in pages}
    used_excerpts: set[str] = set()

    def read(node: Node) -> dict | None:
        name = _text(node, "name")
        if excerpts is None:
            # The point comes from these pages in any case, so without a usable page number all of them are cited.
            page_numbers = _cited_pages(_optional(node, "pages"), supplied) or sorted(supplied)
            summary = _text(node, "summary")
            if not normalize_name(name) or not summary:
                raise ValueError("Every knowledge point needs a name and a summary.")
        else:
            source_key = _text(node, "source")
            if (
                source_key not in excerpts
                or {child.tag for child in node.children} != _GROUNDED_KP_FIELDS
            ):
                raise ValueError("Every knowledge point must select a supplied source passage.")
            if source_key in used_excerpts:
                return None
            page, quote = excerpts[source_key]
            labels = _excerpt_labels()
            if not normalize_name(name) or name not in quote:
                name = labels["analysis_source_title"].format(page=page, source_key=source_key)
            used_excerpts.add(source_key)
            summary = labels["analysis_source_excerpt"].format(quote=quote)
            page_numbers = [page]

        def listed(tag: str) -> list[str]:
            return [text for child in node.many(tag) if (text := child.text.strip())]

        return {
            "unit_id": unit_id,
            "name": name,
            "norm_name": normalize_name(name),
            "kind": _word(_optional(node, "kind"), _KP_KINDS, _KINDS_MEANT, "concept"),
            "summary": summary,
            "must_know": listed("must_know"),
            "formula": _optional(node, "formula") or None,
            "pitfalls": listed("pitfall"),
            "question_types": listed("question_type"),
            "importance": _word(_optional(node, "importance"), _IMPORTANCE, _IMPORTANCE_MEANT, "important"),
            "difficulty": _difficulty(_optional(node, "difficulty")),
            "assumed": False,
            "source_refs": [
                {"material_id": material_id, "page_no": page_no} for page_no in page_numbers
            ],
            "prerequisite_names": listed("prerequisite"),
            "prerequisite_ids": [],
        }

    nodes = _root_nodes(raw, "kp")
    if not nodes and not re.search(r"<none\s*/?>", raw):
        raise ValueError("Expected <kp> blocks, or <none/> if these pages teach nothing.")
    read_points, complete = _read_each(nodes, read, strict=strict)
    points = [
        {"id": f"candidate-{order}", "ord": order, **point}
        for order, point in enumerate(point for point in read_points if point)
    ]
    return {"knowledge_points": points, "complete": complete}


def _source_excerpts(pages: list[dict]) -> dict[str, tuple[int, str]]:
    excerpts = {}
    for page in pages:
        paragraphs = [part.strip() for part in re.split(r"\r?\n[^\S\r\n]*\r?\n", page["markdown"])]
        readable = [part for part in paragraphs if part]
        body = [part for part in readable if any(
            not line.lstrip().startswith(("#", "<!--")) for line in part.splitlines() if line.strip()
        )]
        for paragraph in body or readable:
            excerpts[f"s{len(excerpts) + 1}"] = (page["page_no"], paragraph)
    return excerpts


async def extract_knowledge_points(
    gateway: LLMGateway,
    *,
    course_id: str,
    material: dict,
    section: dict,
    pages: list[dict],
) -> dict:
    """Extract model-facing KP candidates without repository side effects. `complete` is false if a block was lost."""
    material_id = str(material["id"])
    unit_id = str(section.get("unit_id") or section["id"])
    page_payload = [
        {"page_no": int(page["page_no"]), "markdown": str(page.get("markdown", ""))}
        for page in pages
    ]
    variables = {
        "course_context": _json_block("course", {"id": course_id, "material": material, "section": section}),
        "page_content": _json_block("pages", page_payload),
    }
    excerpts = _source_excerpts(page_payload)
    local_variant = LocalTaggedVariant(
        prompt_name="analysis/kp_extract_grounded",
        variables={
            **variables,
            "page_content": _json_block("passages", [
                {"source_key": key, "page_no": page, "quote": text}
                for key, (page, text) in excerpts.items()
            ]),
        },
        grammar=source_selection_grammar(len(excerpts)),
        parse=_strict_once(lambda raw, strict: _parse_kps(
            raw, strict, material_id=material_id, unit_id=unit_id, pages=page_payload, excerpts=excerpts,
        )),
    ) if excerpts else None
    return await gateway.complete_tagged(
        "analysis",
        "analysis/kp_extract",
        variables,
        parse=_strict_once(lambda raw, strict: _parse_kps(
            raw, strict, material_id=material_id, unit_id=unit_id, pages=page_payload,
        )),
        cache=True,
        max_tokens=6144,
        local_variant=local_variant,
    )


def _parse_reduce(raw: str, strict: bool = True, *, candidate_keys: set[str]) -> dict:
    """A merge or an order that names something unknown is left out; the points themselves are not touched by it."""
    seen: set[str] = set()

    def merge(node: Node) -> tuple[list[str], str]:
        members = [child.text.strip() for child in node.many("member")]
        if not members or any(member not in candidate_keys or member in seen for member in members):
            raise ValueError("Merge groups must contain unique candidate keys.")
        seen.update(members)
        return members, _optional(node, "name")

    def edge(node: Node) -> tuple[str, str]:
        before, after = _text(node, "before"), _text(node, "after")
        if before not in candidate_keys or after not in candidate_keys or before == after:
            raise ValueError("Edge refers to an unknown candidate.")
        return before, after

    def external(node: Node) -> dict:
        used_by = {child.text.strip() for child in node.many("used_by")}
        if not used_by <= candidate_keys:
            raise ValueError("External prerequisite refers to an unknown candidate.")
        return {"name": _text(node, "name"), "used_by": sorted(used_by)}

    found = {}
    for tag, read in (("merge", merge), ("edge", edge), ("external", external)):
        try:
            found[tag], _ = _read_each(_root_nodes(raw, tag), read, strict=strict)
        except ValueError:
            if strict:
                raise
            found[tag] = []
    return {
        "groups": [members for members, _ in found["merge"]] + [[key] for key in sorted(candidate_keys - seen)],
        "names": found["merge"],
        "edges": found["edge"],
        "external": [entry for entry in found["external"] if len(entry["used_by"]) >= 2],
    }


def _merge_point(group: list[dict], canonical_name: str = "") -> dict:
    ordered = sorted(group, key=lambda point: (point.get("ord", 0), point["name"]))
    richest = max(ordered, key=lambda point: len(point.get("summary", "")))
    merged = deepcopy(richest)
    merged["name"] = canonical_name or ordered[0]["name"]
    merged["norm_name"] = normalize_name(merged["name"])
    merged["unit_id"] = ordered[0]["unit_id"]
    merged["ord"] = min(point.get("ord", 0) for point in ordered)
    merged["importance"] = max(ordered, key=lambda point: _IMPORTANCE[point["importance"]])["importance"]
    merged["difficulty"] = max(int(point.get("difficulty", 1)) for point in ordered)
    for field in ("must_know", "pitfalls", "question_types", "prerequisite_names"):
        merged[field] = list(dict.fromkeys(value for point in ordered for value in point.get(field, [])))
    merged["source_refs"] = [
        dict(ref) for ref in {
            (ref["material_id"], int(ref["page_no"])): ref
            for point in ordered for ref in point.get("source_refs", [])
        }.values()
    ]
    merged["prerequisite_ids"] = []
    return merged


def _would_cycle(edges: dict[str, set[str]], before: str, after: str) -> bool:
    pending = [after]
    visited = set()
    while pending:
        current = pending.pop()
        if current == before:
            return True
        if current not in visited:
            visited.add(current)
            pending.extend(edges.get(current, ()))
    return False


def _finalize_reduction(
    *,
    course_id: str,
    units: list[dict],
    candidates: list[dict],
    existing_points: list[dict],
    reduced: dict,
    group_names: dict[frozenset[str], str] | None = None,
) -> dict:
    by_key = {f"c{index}": deepcopy(point) for index, point in enumerate(candidates)}
    key_to_point: dict[str, dict] = {}
    points = []
    existing = {(point["unit_id"], point["norm_name"]): point for point in existing_points}
    unit_order = {unit["id"]: int(unit.get("ord", index)) for index, unit in enumerate(units)}
    # A file that was removed and comes back has new sections. Its points are the old ones, known by their names.
    without_unit = defaultdict(list)
    for point in existing_points:
        if point["unit_id"] not in unit_order:
            without_unit[point["norm_name"]].append(point)
    groups = _merge_same_names(by_key, reduced["groups"])
    for members in groups:
        merged = _merge_point(
            [by_key[key] for key in members],
            (group_names or {}).get(frozenset(members), ""),
        )
        old = existing.get((merged["unit_id"], merged["norm_name"]))
        if old is None:
            old = next((
                existing[(by_key[key]["unit_id"], by_key[key]["norm_name"])]
                for key in members
                if (by_key[key]["unit_id"], by_key[key]["norm_name"]) in existing
            ), None)
        if old is None and len(without_unit[merged["norm_name"]]) == 1:
            old = without_unit.pop(merged["norm_name"])[0]
        merged["id"] = old["id"] if old else _stable_id(
            "kp", course_id, merged["unit_id"], merged["norm_name"],
        )
        if old and old.get("locked"):
            for field in old.get("locked", []):
                if field in old:
                    merged[field] = deepcopy(old[field])
            merged["locked"] = list(old["locked"])
        points.append(merged)
        for key in members:
            key_to_point[key] = merged

    by_norm = defaultdict(list)
    for point in points:
        by_norm[point["norm_name"]].append(point)
    proposed = []
    for before_key, after_key in reduced["edges"]:
        before, after = key_to_point[before_key], key_to_point[after_key]
        proposed.append((before, after))
    for point in points:
        for name in point.pop("prerequisite_names", []):
            matches = by_norm.get(normalize_name(name), [])
            if len(matches) == 1:
                proposed.append((matches[0], point))
    mentions = defaultdict(dict)
    for external in reduced["external"]:
        norm = normalize_name(external["name"])
        mentions[norm].update((key, external["name"]) for key in external["used_by"])
    for norm, references in mentions.items():
        dependents = list({key_to_point[key]["id"]: key_to_point[key] for key in references}.values())
        if len(dependents) < 2 or norm in by_norm:
            continue
        first = min(dependents, key=lambda point: (unit_order.get(point["unit_id"], 0), point["ord"]))
        assumed = {
            "id": _stable_id("kp", course_id, "assumed", norm),
            "unit_id": first["unit_id"],
            "name": next(iter(references.values())),
            "norm_name": norm,
            "kind": "concept",
            "summary": "",
            "must_know": [],
            "formula": None,
            "pitfalls": [],
            "question_types": [],
            "importance": "important",
            "difficulty": 2,
            "assumed": True,
            "ord": -1,
            "source_refs": [],
            "prerequisite_ids": [],
        }
        points.append(assumed)
        proposed.extend((assumed, dependent) for dependent in dependents)

    graph: dict[str, set[str]] = defaultdict(set)
    for before, after in sorted(
        proposed,
        key=lambda pair: (
            unit_order.get(pair[1]["unit_id"], 0), pair[1]["ord"],
            unit_order.get(pair[0]["unit_id"], 0), pair[0]["ord"],
        ),
    ):
        if before["id"] == after["id"]:
            continue
        before_pos = (unit_order.get(before["unit_id"], 0), before["ord"])
        after_pos = (unit_order.get(after["unit_id"], 0), after["ord"])
        if not before.get("assumed") and before_pos > after_pos:
            continue
        if not _would_cycle(graph, before["id"], after["id"]):
            graph[before["id"]].add(after["id"])
            after["prerequisite_ids"].append(before["id"])
    for point in points:
        point["prerequisite_ids"] = sorted(set(point["prerequisite_ids"]))
    return {"units": deepcopy(units), "knowledge_points": points, "warnings": []}


def _merge_same_names(by_key: dict[str, dict], groups: list[list[str]]) -> list[list[str]]:
    merged: dict[int, list[str]] = {}
    known: dict[tuple[str, str], int] = {}
    for index, group in enumerate(groups):
        identities = [
            (by_key[key]["unit_id"], by_key[key]["norm_name"]) for key in group
        ]
        previous = {known[identity] for identity in identities if identity in known}
        combined = list(group)
        for matched in sorted(previous):
            combined.extend(merged.pop(matched))
        merged[index] = combined
        for key in combined:
            point = by_key[key]
            known[(point["unit_id"], point["norm_name"])] = index
    return list(merged.values())


def _find(parent: dict[str, str], key: str) -> str:
    while parent[key] != key:
        parent[key] = parent[parent[key]]
        key = parent[key]
    return key


def _union(parent: dict[str, str], rank: dict[str, int], left: str, right: str) -> None:
    left_root, right_root = _find(parent, left), _find(parent, right)
    if left_root == right_root:
        return
    if rank[left_root] < rank[right_root]:
        left_root, right_root = right_root, left_root
    parent[right_root] = left_root
    if rank[left_root] == rank[right_root]:
        rank[left_root] += 1


async def reduce_knowledge_points(
    gateway: LLMGateway,
    *,
    course_id: str,
    units: list[dict],
    candidates: list[dict],
    existing_points: list[dict] | None = None,
    use_embeddings: bool = False,
) -> dict:
    """Bring points that mean the same together. If the model's reply is of no use, similar points stay apart."""
    if not candidates:
        return {"units": deepcopy(units), "knowledge_points": [], "warnings": []}
    keyed = {
        f"c{index}": {
            "key": f"c{index}", "unit_id": point["unit_id"], "name": point["name"],
            "summary": point["summary"][:420], "prerequisite_names": point.get("prerequisite_names", [])[:6],
        }
        for index, point in enumerate(candidates)
    }
    keys = list(keyed)
    parent = {key: key for key in keys}
    rank = {key: 0 for key in keys}
    reduced = {"groups": [], "names": [], "edges": [], "external": []}
    warnings: set[str] = set()

    async def reconcile(batch: list[str]) -> None:
        unit_ids = {keyed[key]["unit_id"] for key in batch}
        variables = {
            "course_context": _json_block("course", {"id": course_id, "units": [u for u in units if u["id"] in unit_ids]}),
            "knowledge_candidates": _json_block("candidates", [keyed[key] for key in batch]),
        }
        batch_set = set(batch)

        def read(raw: str, strict: bool) -> dict:
            return _parse_reduce(raw, strict, candidate_keys=batch_set)

        grammar = kp_reduce_grammar(batch)
        try:
            result = await gateway.complete_tagged(
                "analysis", "analysis/kp_reduce",
                variables,
                parse=_strict_once(read), cache=True, max_tokens=6144,
                local_variant=LocalTaggedVariant(
                    "analysis/kp_reduce", variables, grammar, _strict_once(read), max_tokens=4096,
                ) if grammar else None,
            )
        except LLMOutputError as error:
            logger.warning("Similar knowledge points were not merged", extra={"error_type": error.public_code})
            warnings.add("points_not_merged")
            return
        for group in result["groups"]:
            for key in group[1:]:
                _union(parent, rank, group[0], key)
        reduced["names"].extend(result["names"])
        reduced["edges"].extend(result["edges"])
        reduced["external"].extend(result["external"])

    by_unit = defaultdict(list)
    for key in keys:
        by_unit[keyed[key]["unit_id"]].append(key)
    batches = [keys] if len(keys) <= 64 else [
        members[offset:offset + 64] for members in by_unit.values() for offset in range(0, len(members), 64)
    ]
    for batch in batches:
        await reconcile(batch)

    neighbors = defaultdict(list)
    for key, point in keyed.items():
        neighbors[normalize_name(point["name"])].append(key)
    pairs = {
        (members[0], key) for members in neighbors.values() for key in members[1:]
        if keyed[key]["unit_id"] != keyed[members[0]]["unit_id"]
    }
    vectors = None
    if use_embeddings and len(keys) > 1:
        try:
            vectors = await gateway.embed([f"{point['name']}\n{point['summary']}" for point in candidates], cache=True)
        except ProviderError as error:
            logger.warning("Knowledge points were not compared by meaning", extra={"error_type": type(error).__name__})
            warnings.add("points_not_merged")
    if vectors is not None:
        vectors = vectors / np.maximum(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12)
        for index, vector in enumerate(vectors):
            scores = vectors[index + 1:] @ vector
            for offset in np.flatnonzero(scores >= 0.90):
                _union(parent, rank, keys[index], keys[index + 1 + int(offset)])
            plausible = np.flatnonzero((scores >= 0.80) & (scores < 0.90))
            top = sorted(plausible, key=lambda offset: (-float(scores[offset]), offset))[:3]
            pairs.update((keys[index], keys[index + 1 + int(offset)]) for offset in top)

    pending = sorted((left, right) for left, right in pairs if _find(parent, left) != _find(parent, right))
    for offset in range(0, len(pending), 12):
        await reconcile(list(dict.fromkeys(key for pair in pending[offset:offset + 12] for key in pair)))

    grouped: dict[str, list[str]] = defaultdict(list)
    for key in keys:
        grouped[_find(parent, key)].append(key)
    reduced["groups"] = list(grouped.values())
    group_names = {}
    for members in reduced["groups"]:
        member_set = set(members)
        proposals = [
            (len(proposal_members), name)
            for proposal_members, name in reduced["names"]
            if name and set(proposal_members).issubset(member_set)
        ]
        if proposals:
            group_names[frozenset(members)] = max(proposals, key=lambda proposal: proposal[0])[1]
    result = _finalize_reduction(
        course_id=course_id,
        units=units,
        candidates=candidates,
        existing_points=existing_points or [],
        reduced=reduced,
        group_names=group_names,
    )
    return {**result, "warnings": sorted(warnings)}


def _pages_with(text: str, pages: list[dict]) -> list[int]:
    wanted = normalize_name(text)[:60]
    return [int(page["page_no"]) for page in pages if wanted and wanted in normalize_name(page["markdown"])]


def _parse_exam(
    raw: str, strict: bool = True, *, course_id: str, material: dict, pages: list[dict], partial: bool = False,
) -> dict:
    """Read the paper as it is printed. `_number_questions` then gives every question a label of its own."""
    material_id = str(material["id"])
    supplied = {int(page["page_no"]) for page in pages}
    # Two papers in one file have no common name, year or score.
    paper_nodes = _root_nodes(raw, "paper")
    paper_node = paper_nodes[0] if len(paper_nodes) == 1 else Node(tag="paper")
    paper_name = _optional(paper_node, "name")
    printed_year = re.search(r"(?<!\d)(?:19|20)\d{2}(?!\d)", _optional(paper_node, "year"))
    year = int(printed_year[0]) if printed_year else material.get("year")
    paper = {
        "id": _stable_id("paper", course_id, material_id, paper_name, printed_year[0] if printed_year else ""),
        "material_id": material_id,
        "name": paper_name,
        "year": int(year) if year is not None else None,
        "full_score": _points(_optional(paper_node, "full_score")),
        "reserved_for_mock": False,
    }

    def read(node: Node) -> dict:
        stem = _text(node, "stem")
        if not normalize_name(stem):
            raise ValueError("Every exam item needs its stem.")
        options: dict[str, str] = {}
        for option in node.many("option"):
            options.setdefault(_text(option, "key"), _text(option, "text"))
        item_type = _word(_optional(node, "type"), _ITEM_TYPES, _ITEM_TYPES_MEANT, "short")
        if strict and item_type in {"choice", "multi"} and len(options) < 2:
            raise ValueError("Choice items require at least two options.")
        cited = _cited_pages(_optional(node, "pages"), supplied) or _pages_with(stem, pages)
        return {
            "id": "",
            "material_id": material_id,
            "paper_id": paper["id"],
            "parent_item_id": None,
            "no": _optional(node, "no"),
            "type": item_type,
            "stem": stem,
            "options": options,
            "answer": _optional(node, "answer") or None,
            "solution": _optional(node, "solution") or None,
            "score": _points(_optional(node, "score")),
            "difficulty": _difficulty(_optional(node, "difficulty")),
            "answer_status": "unverified",
            "page_refs": [
                {"material_id": material_id, "page_no": page_no} for page_no in cited
            ],
            "kp_ids": [],
            "_parent_no": _optional(node, "parent_no"),
        }

    items, complete = _read_each(_root_nodes(raw, "item"), read, strict=strict)
    if not items and not partial:
        raise ValueError("Expected at least one exam item.")
    return {"paper": paper, "items": items, "complete": complete}


def _number_questions(items: list[dict], *, course_id: str) -> set[str]:
    """Give every question a label of its own and link sub-questions. Return the numbers that are printed only once.

    Two sections of a paper may both start at 1. The second question 1 becomes "1 (2)", and a repeated sub-question
    is named after its question: "(1)" of question 18 becomes "18(1)".
    """
    printed = [_exam_number(item["no"]) for item in items]
    taken = {number for number in printed if number}
    seen: set[str] = set()
    for order, (item, number) in enumerate(zip(items, printed, strict=True), start=1):
        if number and number not in seen:
            seen.add(number)
            continue
        parent = item["_parent_no"]
        base = item["no"] or str(order)
        options = [base] if not number else []
        options += [f"{parent}{base}"] if parent and _exam_number(parent) != number else []
        options += [f"{base} ({count})" for count in range(2, len(items) + 2)]
        label = next(option for option in options if _exam_number(option) not in taken)
        taken.add(_exam_number(label))
        item["no"] = label
    for order, item in enumerate(items):
        item["ord"] = order
        item["id"] = _stable_id("item", course_id, item["material_id"], item["no"], normalize_name(item["stem"]))
    for order, item in enumerate(items):
        parent = _exam_number(item.pop("_parent_no"))
        same_number = [other for other, number in enumerate(printed) if parent and number == parent and other != order]
        # The question printed last before this one, as a sub-question follows its question.
        before = [other for other in same_number if other < order]
        found = items[before[-1] if before else same_number[0]] if same_number else None
        item["parent_item_id"] = found["id"] if found else None
    return {number for number in printed if number and printed.count(number) == 1}


async def _segment_exam_part(
    gateway: LLMGateway, course_id: str, material: dict, pages: list[dict], part: int | None = None,
) -> dict:
    context = {"id": course_id, "material": material}
    if part is not None:
        context["part"] = part
    variables = {
        "course_context": _json_block("course", context),
        "page_content": _json_block("pages", pages),
    }

    def read(raw: str, strict: bool) -> dict:
        return _parse_exam(
            raw, strict, course_id=course_id, material=material, pages=pages, partial=part is not None,
        )

    grammar = exam_segment_grammar([int(p["page_no"]) for p in pages], partial=part is not None)
    return await gateway.complete_tagged(
        "analysis",
        "analysis/exam_segment",
        variables,
        parse=_strict_once(read),
        cache=True,
        max_tokens=8192,
        local_variant=LocalTaggedVariant(
            "analysis/exam_segment", variables, grammar, _strict_once(read), max_tokens=6144,
        ) if grammar else None,
    )


def _exam_parts(pages: list[dict], *, chars: int = 9_000, overlap: int = 3_000) -> list[list[dict]]:
    material = "".join(page["markdown"] + "\n\n" for page in pages)
    ranges = []
    offset = 0
    for page in pages:
        end = offset + len(page["markdown"]) + 2
        ranges.append((page["page_no"], offset, end))
        offset = end
    return [
        [{"page_no": no, "markdown": material[max(left, start - overlap):min(right, start + chars)]}
         for no, left, right in ranges if right > start - overlap and left < start + chars]
        for start in range(0, len(material), chars)
    ]


def _exam_number(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value)).casefold()


def _same_question(one: dict, other: dict) -> bool:
    """Two neighbouring parts of a paper overlap, so a question can come up in both."""
    if _exam_number(one["no"]) != _exam_number(other["no"]):
        return False
    pages = {ref["page_no"] for ref in one["page_refs"]} & {ref["page_no"] for ref in other["page_refs"]}
    left, right = normalize_name(one["stem"]), normalize_name(other["stem"])
    return bool(pages) and (left in right or right in left)


def _exam_references(raw: str, pages: set[int], questions: set[str]) -> list[dict]:
    refs = []
    for node in _root_nodes(raw, "reference"):
        no = _exam_number(_optional(node, "no"))
        answer, solution = _optional(node, "answer"), _optional(node, "solution")
        if no in questions and (answer or solution):
            cited = _cited_pages(_optional(node, "pages"), pages)
            refs.append({"no": no, "answer": answer, "solution": solution, "pages": cited})
    return refs


def source_exam_packet(
    gateway: LLMGateway, *, course_id: str, material: dict, pages: list[dict],
) -> dict | None:
    if not getattr(getattr(gateway, "registry", None), "offline", False):
        return None
    parsed = parse_explicit_exam(pages)
    if parsed is None:
        return None
    title, questions = parsed
    material_id = str(material["id"])
    year = material.get("year")
    name = material.get("exam_name") or title or material.get("title") or "Exam"
    paper = {
        "id": _stable_id("paper", course_id, material_id, name, ""),
        "material_id": material_id,
        "name": name,
        "year": int(year) if year is not None else None,
        "full_score": None,
        "reserved_for_mock": False,
    }
    items = []
    for order, question in enumerate(questions):
        page_numbers = question.pop("pages")
        items.append({
            **question,
            "id": _stable_id("item", course_id, material_id, question["no"], normalize_name(question["stem"])),
            "material_id": material_id,
            "paper_id": paper["id"],
            "parent_item_id": None,
            "score": None,
            "difficulty": 2,
            "answer_status": "unverified",
            "page_refs": [{"material_id": material_id, "page_no": page_no} for page_no in page_numbers],
            "kp_ids": [],
            "ord": order,
        })
    return {"paper": paper, "items": items}


async def segment_exam(
    gateway: LLMGateway, *, course_id: str, material: dict, pages: list[dict],
) -> dict:
    """Read a paper question by question. `complete` is false if a part of it could not be read."""
    page_payload = [{"page_no": int(p["page_no"]), "markdown": str(p.get("markdown", ""))} for p in pages]
    if sum(len(page["markdown"]) + 2 for page in page_payload) <= 9_000:
        packet = await _segment_exam_part(gateway, course_id, material, page_payload)
        _number_questions(packet["items"], course_id=course_id)
        return packet

    parts = _exam_parts(page_payload)
    packets = []
    failure = None
    for index, part in enumerate(parts, start=1):
        try:
            packets.append(await _segment_exam_part(gateway, course_id, material, part, index))
        except LLMOutputError as error:
            logger.warning("A part of a paper could not be read", extra={"error_type": error.public_code})
            failure = error
    questions: list[dict] = []
    for packet in packets:
        for item in packet["items"]:
            index = next((i for i, other in enumerate(questions) if _same_question(other, item)), None)
            if index is None:
                questions.append(item)
                continue
            longer, shorter = sorted((questions[index], item), key=lambda one: -len(one["stem"]))
            for field in ("answer", "solution"):
                longer[field] = longer[field] if longer[field] is not None else shorter[field]
            questions[index] = longer
    if not questions:
        raise failure or LLMOutputError(
            public_detail="The model found no question in the paper.", prompt_name="analysis/exam_segment",
        )
    complete = failure is None and all(packet["complete"] for packet in packets)
    paper = next((packet["paper"] for packet in packets if packet["paper"]["name"]), packets[0]["paper"])
    paper = {**paper, "name": paper["name"] or material.get("exam_name") or material.get("title") or "Exam"}
    printed_once = _number_questions(questions, course_id=course_id)
    items = {_exam_number(item["no"]): item for item in questions}

    # If a number occurs twice, nobody can tell which of the two questions an answer in the key belongs to.
    needs_reference = {no for no in printed_once if not items[no]["answer"] or not items[no]["solution"]}
    references = defaultdict(list)
    for part in parts if needs_reference and material.get("has_answers") is not False else ():
        valid_pages = {p["page_no"] for p in part}
        try:
            result = await gateway.complete_tagged(
                "analysis", "analysis/exam_reference",
                {
                    "exam_items": _json_block("question_numbers", [items[no]["no"] for no in items if no in needs_reference]),
                    "page_content": _json_block("pages", part),
                },
                parse=lambda raw: _exam_references(raw, valid_pages, needs_reference), cache=True, max_tokens=8192,
            )
        except LLMOutputError as error:
            logger.warning("An answer key could not be read", extra={"error_type": error.public_code})
            complete = False
            continue
        for ref in result:
            references[ref["no"]].append(ref)

    for no, item in items.items():
        item["paper_id"] = paper["id"]
        for field in ("answer", "solution"):
            originals = {ref[field] for ref in references[no] if ref[field]}
            if not item[field] and len(originals) == 1:
                item[field] = originals.pop()
                cited = {page for ref in references[no] if ref[field] == item[field] for page in ref["pages"]}
                known = {ref["page_no"] for ref in item["page_refs"]}
                item["page_refs"].extend({"material_id": item["material_id"], "page_no": page} for page in sorted(cited - known))
    return {"paper": paper, "items": questions, "complete": complete}


def _item_map_grammar(item_keys: list[str], kp_keys: list[str]) -> str | None:
    order = " ".join(f"map-{key} ws" for key in item_keys)
    longest_kp = max(kp_keys, key=len)
    worst_characters = len("</think>   ") + sum(
        len(f"<map>   <item>{key}</item>   </map>   ") + 3 * len(f"<kp>{longest_kp}</kp>   ")
        for key in item_keys
    )
    if worst_characters > 4096:
        return None
    rules = [f'root ::= "</think>" ws {order}', r'ws ::= [ \t\r\n]{0,3}']
    rules.extend(
        f'map-{key} ::= "<map>" ws "<item>{key}</item>" ws (point ws){{0,3}} "</map>"'
        for key in item_keys
    )
    points = " | ".join(json.dumps(key) for key in kp_keys)
    rules.append(f'point ::= "<kp>" ({points}) "</kp>"')
    return "\n".join(rules)


def _parse_item_maps(raw: str, strict: bool = True, *, item_keys: set[str], kp_keys: set[str]) -> dict[str, list[str]]:
    def read(node: Node) -> tuple[str, list[str]]:
        item_key = _text(node, "item")
        kp_values = list(dict.fromkeys(child.text.strip() for child in node.many("kp")))
        if item_key not in item_keys or any(key not in kp_keys for key in kp_values):
            raise ValueError("Item mapping refers to an unknown key.")
        return item_key, kp_values[:3]

    nodes = _root_nodes(raw, "map")
    if not nodes:
        raise ValueError("Expected one <map> for every item.")
    mapped, _ = _read_each(nodes, read, strict=strict)
    return {key: [] for key in item_keys} | dict(mapped)


async def map_exam_items(
    gateway: LLMGateway,
    *,
    course_id: str,
    items: list[dict],
    knowledge_points: list[dict],
) -> dict:
    if not items:
        return {"items": []}
    if not knowledge_points:
        return {"items": [{**item, "kp_ids": []} for item in items]}
    kp_payload = [
        {"key": f"k{index}", "name": point["name"], "summary": point.get("summary", "")}
        for index, point in enumerate(knowledge_points)
    ]
    point_terms = {
        point["key"]: (set(extract_terms(point["name"])), set(extract_terms(point["summary"])))
        for point in kp_payload
    }
    item_payload = []
    for index, item in enumerate(items):
        terms = set(extract_terms(item["stem"]))
        ranked = sorted(
            point_terms,
            key=lambda key: 2 * len(terms & point_terms[key][0]) + len(terms & point_terms[key][1]),
            reverse=True,
        )
        item_payload.append({
            "key": f"i{index}", "stem": item["stem"], "type": item["type"],
            "candidate_keys": ranked[:8],
        })
    variables = {
        "course_context": _json_block("course", {"id": course_id}),
        "exam_items": _json_block("items", item_payload),
        "knowledge_candidates": _json_block("knowledge_points", kp_payload),
    }
    item_keys = [item["key"] for item in item_payload]
    kp_keys = [point["key"] for point in kp_payload]
    item_key_set, kp_key_set = set(item_keys), set(kp_keys)

    def read(raw: str, strict: bool) -> dict[str, list[str]]:
        return _parse_item_maps(raw, strict, item_keys=item_key_set, kp_keys=kp_key_set)

    grammar = _item_map_grammar(item_keys, kp_keys)
    mapping = await gateway.complete_tagged(
        "analysis",
        "analysis/item_map",
        variables,
        parse=_strict_once(read),
        cache=True,
        max_tokens=4096,
        local_variant=LocalTaggedVariant(
            prompt_name="analysis/item_map", variables=variables, grammar=grammar, parse=_strict_once(read),
            max_tokens=2048,
        ) if grammar else None,
    )
    kp_ids = {point["key"]: knowledge_points[index]["id"] for index, point in enumerate(kp_payload)}
    mapped = deepcopy(items)
    for index, item in enumerate(mapped):
        item["kp_ids"] = [kp_ids[key] for key in mapping[f"i{index}"]]
    return {"items": mapped}


def _parse_generated_items(raw: str, strict: bool = True, *, course_id: str, kp_ids: set[str]) -> dict:
    def read(node: Node) -> dict:
        kp_id = _text(node, "kp")
        item_type = _word(_optional(node, "type"), _ITEM_TYPES, _ITEM_TYPES_MEANT, "")
        if kp_id not in kp_ids or item_type not in {"choice", "multi", "numeric"}:
            raise ValueError("Diagnostic item has an invalid target or type.")
        options = {
            _text(option, "key"): _text(option, "text") for option in node.many("option")
        }
        if item_type in {"choice", "multi"} and len(options) < 2:
            raise ValueError("Diagnostic choice item needs options.")
        stem = _text(node, "stem")
        return {
            "id": _stable_id("diagnostic-candidate", course_id, kp_id, normalize_name(stem)),
            "type": item_type,
            "stem": stem,
            "options": options,
            "answer": _text(node, "answer"),
            "solution": _text(node, "solution"),
            "score": None,
            "difficulty": _difficulty(_optional(node, "difficulty")),
            "answer_status": "unverified",
            "page_refs": [],
            "kp_ids": [kp_id],
            "purpose": "diagnostic",
            "origin": "generated",
        }

    items, _ = _read_each(_root_nodes(raw, "item"), read, strict=strict)
    return {"items": [{**item, "no": str(order)} for order, item in enumerate(items, start=1)]}


async def generate_diagnostic_items(
    gateway: LLMGateway,
    *,
    course_id: str,
    knowledge_points: list[dict],
    existing_items: list[dict],
    count_per_kp: int = 1,
) -> dict:
    if count_per_kp not in {1, 2}:
        raise ValueError("count_per_kp must be one or two.")
    targets = knowledge_points[:30]
    if not targets:
        return {"items": []}
    kp_ids = {point["id"] for point in targets}
    variables = {
        "course_context": _json_block("course", {"id": course_id}),
        "knowledge_candidates": _json_block("knowledge_points", targets),
        "existing_items": _json_block("existing_items", existing_items),
        "generation_count": str(count_per_kp),
    }

    def read(raw: str, strict: bool) -> dict:
        return _parse_generated_items(raw, strict, course_id=course_id, kp_ids=kp_ids)

    grammar = diagnostic_generate_grammar(kp_ids, max_items=min(len(targets) * count_per_kp, 6))
    return await gateway.complete_tagged(
        "analysis",
        "analysis/diagnostic_generate",
        variables,
        parse=_strict_once(read),
        cache=True,
        max_tokens=8192,
        local_variant=LocalTaggedVariant(
            "analysis/diagnostic_generate", variables, grammar, _strict_once(read), max_tokens=2048,
        ) if grammar else None,
    )


def _shortened(text: str, limit: int = _SUMMARY_LIMIT) -> str:
    """Keep the sentences that fit, or else the words that fit."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    ends = [end.end() for end in re.finditer(r"[。！？!?；]|\.(?=\s)", text[:limit + 1]) if end.end() <= limit]
    if ends and ends[-1] > limit // 4:
        return text[:ends[-1]]
    words = text[:limit - 1]
    space = words.rfind(" ")
    return f"{(words[:space] if space > limit // 2 else words).rstrip('，,、 ')}…"


def _parse_brief(raw: str) -> dict:
    nodes = _root_nodes(raw, "brief")
    if len(nodes) != 1:
        raise ValueError("Expected one course brief.")
    node = nodes[0]
    return {
        "summary": _shortened(_text(node, "summary")),
        "top_points": [child.text.strip() for child in node.many("top_point") if child.text.strip()][:10],
        "defer_points": [child.text.strip() for child in node.many("defer_point") if child.text.strip()],
    }


async def generate_course_brief(
    gateway: LLMGateway,
    *,
    course_id: str,
    course_name: str,
    knowledge_points: list[dict],
    exam_items: list[dict],
) -> dict:
    variables = {
        "course_context": _json_block("course", {"id": course_id, "name": course_name}),
        "knowledge_candidates": _json_block("knowledge_points", knowledge_points),
        "exam_items": _json_block("exam_items", exam_items),
    }
    return await gateway.complete_tagged(
        "analysis",
        "analysis/course_brief",
        variables,
        parse=_parse_brief,
        cache=True,
        max_tokens=2048,
        local_variant=LocalTaggedVariant(
            "analysis/course_brief", variables, COURSE_BRIEF_GRAMMAR, _parse_brief, max_tokens=1024,
        ),
    )


async def check_summary_support(gateway: LLMGateway, point: dict, pages: list[dict]) -> bool:
    if not pages:
        return False

    def parse(raw: str) -> bool:
        nodes = _root_nodes(raw, "support")
        verdict = nodes[0].text.strip(" .\n\t").casefold() if len(nodes) == 1 else ""
        if verdict not in {"supported", "unsupported"}:
            raise ValueError("Expected a source support verdict.")
        return verdict == "supported"

    variables = {
        "knowledge_candidates": _json_block("point", {key: point[key] for key in ("name", "summary")}),
        "page_content": _json_block("source_pages", pages),
    }
    return await gateway.complete_tagged(
        "analysis", "analysis/kp_faithful", variables,
        parse=parse, cache=True, max_tokens=1024,
        local_variant=LocalTaggedVariant(
            prompt_name="analysis/kp_faithful", variables=variables, grammar=SOURCE_SUPPORT_GRAMMAR, parse=parse,
        ),
    )
