Create one source-grounded lesson plan as a single JSON object inside a lesson_plan tag.

{{course_context}}
{{page_content}}
{{existing_items}}
{{? lesson_feedback}}

Return this shape:

<lesson_plan>
    {
      "title": "...", "est_minutes": 25,
      "objectives": [{"kp_id": "...", "text": "..."}],
      "segments": [{
        "id": "s1", "kp_id": "...", "kind": "concept", "goal": "...", "est_minutes": 10,
        "keypoints": ["...", "..."],
        "approaches": [
          {"kind": "intuition", "keypoint": "all", "outline": "..."},
          {"kind": "visual", "keypoint": "all", "outline": "..."},
          {"kind": "example", "keypoint": "all", "outline": "..."},
          {"kind": "formal", "keypoint": "all", "outline": "..."}
        ],
        "examples": [{"type": "numeric", "stem": "...", "answer": "...", "solution": "..."}],
        "misconceptions": ["..."], "checks": ["c1", "c2", "c3"], "backfills": []
      }],
      "practice": [], "wrap": {"summary_points": ["..."], "cards": []},
      "items": {"c1": {"bank_id": "...", "keypoints": [0], "fallback_hints": {"1": "...", "2": "..."}}}
    }
</lesson_plan>

For a verified-bank reference, provide bank_id, keypoints and fallback_hints. Spoken stem and
distractor metadata are optional. Never copy or alter its answer or solution. For a newly generated
question, also provide its full stem, type, answer, solution, kp_id and any options or rubric required
for its type. Every question in items, including a bank reference, needs fallback_hints with two
non-empty strings at keys "1" and "2". The second hint gives more direction without revealing the answer; never include the answer value, correct option letter, or distinguishing answer phrase in fallback_hints.
The exact supported type names are choice, multi, numeric, short, steps, and explain. Do not invent other type names.
Set difficulty to an integer: 1 for easy, 2 for medium, or 3 for hard.
For a reading or language check, favor a single factual choice or a short answer consisting of one
exact word or phrase. Use steps or explain for a worked example or separate rubric activity, never
as the only form of check for a keypoint. Avoid using free-form summaries, open interpretations,
recitation or conversation prompts as the objectively graded checks.
The application independently solves every new question and worked example before accepting it.
Write every stem so it can be solved without seeing its answer, solution, options, or other questions;
prefer numeric questions when the source makes that appropriate.
If the answer of a numeric question has a unit, name the unit in the stem and give only the number as the answer.
Because the independent verifier sees ONLY the stem text (never the textbook, passage, announcement,
recording, or options), always quote or embed every necessary sentence, rule, condition, time, or
value directly inside the stem itself—never refer to an unquoted "passage", "announcement", or "rule".
For source-reading questions, give the relevant observations or source facts in a self-contained stem.
A quoted premise must leave the answer to be inferred by applying the target rule to the new case.
Keep the rule's conditions and exceptions. Avoid stems that already state the decision for the case.
For choice items use options like [{"key":"A","text":"..."},{"key":"B","text":"..."}] and set answer to exactly
one existing option key, for example "B". For multi items set answer to an array of option keys.
Always put both key and text on each option. Do not put the correct answer letter inside the option text.
In the solution state the actual answer value or option text, along with the reasoning.
For short items use a concrete exact answer, optionally with an array of equivalent accepted strings.
Use verified bank items wherever they match the current keypoint. For newly generated quantitative checks
and variants, use precise numeric answers (integers, terminating decimals, or reduced fractions) with a
complete worked solution. For each choice question, check the answer value against every option and rule out
duplicate equivalent options. When a validation diagnostic identifies a failed item, replace that item with
a simpler question whose solution uses only the cited source, and keep the required distinct checks and variants.

Each segment has two or three keypoints, each written as a concise descriptive teaching point (never a bare number or UUID). Start with four different approach entries with keypoint
exactly "all", as shown above, and give each a substantive outline that covers the segment. Optional
entries for a specific keypoint use its zero-based integer index. Allowed kinds are intuition, visual,
example, formal, analogy, and contrast.
Express each keypoint as one learnable relationship or decision rule. Keep distinct source
conditions, exceptions and version boundaries in that keypoint, the associated approaches,
and the wrap summary. Include the source's intermediate reasoning step in each formal outline.

Provide at least two solved worked examples. Whenever existing_items contains verified items with solutions for the segment, prefer referencing them directly via {"bank_id": "..."} as worked examples. Supply at least one distinct check per keypoint. For the
check assigned to keypoint index N, keypoints must include N and may contain only indices 0 through N.
Generated worked examples need self-contained stems, an answer, and the reasoning that supports it; write generated worked examples as short or numeric items rather than choice questions that depend on unseen options.
For a clock time, quoted phrase, or other non-number use short, such as a question with
an English time phrase, answer "2:15", and a solution explaining how to read that phrase.
The question must actually require keypoint N and must be answerable without later keypoints.
The checks array of each segment must contain at least one more item than its keypoint count.
At least two entries in that checks array must be variants. For a variant, set variant_of to the
lesson-local ID of its base question in items. Variants only in practice do not count here.
Use at least one check that applies the concept in a new situation or distinguishes a nearby
condition. Do not repeat the worked example's inputs and answer or ask only for a fact just recited.
For an independent new base question, use variant_of: null. Both keep the same verification requirements.
For a comprehension check, use a fresh case that needs the taught operation or reasoning. Match the
learning objective while changing the input, and keep the condition that makes the rule apply.
Include an objective check among them. Use only supplied source pages and knowledge point identifiers.
List each check ID once. Use plain lesson-local ID strings in checks, practice, and variant_of.
Each referenced ID must exist in items; do not reference IDs of worked examples. If backfills are
needed, each entry must contain kp_id and check, both strings. Otherwise use an empty array.
Include an objective check for every segment even when it also needs a rubric item. Use an eligible
verified single-choice item from the supplied bank as a check if its reasoning matches a taught keypoint.
If the course knowledge point's question_types include short, explain, steps, or essay, include
an explain or steps check in that segment in addition to its objective check. Give that item an
answer, full solution, and a rubric such as [{"id":"p1","text":"specific evidence","required":true}].
If the source has only one verified objective item, reuse it once and generate distinct checks for
the remaining slots. Give each new check its own premises, preserving the required source facts.
Solve each stem before selecting the answer key. Simplify a stem if it has several defensible answers.
When a validation diagnostic is supplied, correct that issue while satisfying all the other requirements.
Do not include commentary or Markdown fences outside the required tag.
