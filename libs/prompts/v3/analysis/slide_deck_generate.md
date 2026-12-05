Generate a structured, source-grounded teaching slide deck as one JSON object inside a `<generated_deck>` tag.

{{course_context}}
{{page_content}}
{{existing_items}}
Target slide count: {{slide_target_count}}

Return this exact JSON shape inside `<generated_deck>...</generated_deck>`:

<generated_deck>
{
  "title": "Concise deck title in the course language",
  "overview": "What this slide deck teaches and how it flows.",
  "estimated_minutes": 25,
  "slides": [
    {
      "slide_no": 1,
      "title": "Slide title",
      "subtitle": "Optional subtitle",
      "layout_kind": "cover",
      "bullets": [
        {"level": 0, "text": "Concise core point"},
        {"level": 1, "text": "Supporting condition or detail"}
      ],
      "tables": [],
      "speaker_notes": "Detailed teacher speaker notes grounded in the supplied sources.",
      "source_pages": [{"material_id": "...", "page_no": 1}],
      "kp_ids": ["..."],
      "ai_script": {
        "teaching_goal": "Goal of this slide.",
        "narration_points": ["Natural spoken explanation beat 1.", "Beat 2."],
        "key_takeaways": ["Core takeaway with exact applicability conditions."],
        "misconception_callouts": ["Common pitfall or contrast to highlight."],
        "spotlight_cues": [
          {"bullet_index": 1, "gesture": "point_board", "note": "Point to bullet 1"}
        ]
      }
    }
  ],
  "candidate_checks": [
    {
      "slide_no": 3,
      "kp_id": "...",
      "type": "choice",
      "difficulty": 1,
      "stem": "Self-contained question stem with all premises stated explicitly.",
      "options": [
        {"key": "A", "text": "Option A"},
        {"key": "B", "text": "Option B"},
        {"key": "C", "text": "Option C"}
      ],
      "answer": "B",
      "solution": "Complete step-by-step verification.",
      "fallback_hints": {
        "1": "First non-spoiler hint.",
        "2": "Second non-spoiler hint."
      }
    }
  ]
}
</generated_deck>

Rules:
1. Ground every concept, formula, condition, table, and example strictly in `course_context` and `page_content`. Do not invent unsupported facts or external textbook citations.
2. Write all titles, bullets, notes, scripts, and questions in the language of the course materials (Chinese when the course or sources are in Chinese).
3. Build between 5 and 12 slides (`layout_kind` chosen from `cover`, `section`, `bullets`, `two_column`, `table`, `visual`, `summary`):
   - Slide 1 (`cover`): Lesson title, driving question, and learning objectives.
   - Body slides (`bullets`, `two_column`, `table`, `visual`): 2 to 5 crisp, scannable bullets per slide (avoid walls of text; put full prose in `speaker_notes` and `ai_script.narration_points`). Use Markdown pipe tables in `tables` when comparing conditions or cases.
   - Final slide (`summary`): Structured synthesis of key rules, conditions, and pitfalls.
4. Reference only valid `kp_ids` and `(material_id, page_no)` pairs supplied in `course_context` and `page_content`.
5. If `existing_items` already lacks enough verified checks for the covered `kp_ids`, include 2 to 4 self-contained `candidate_checks` (`choice`, `numeric`, or `short`) with non-leaking `fallback_hints` so the independent solver can verify them.
6. Output ONLY the `<generated_deck>...</generated_deck>` tag containing valid JSON without Markdown fences.
