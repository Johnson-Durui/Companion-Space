Generate exactly one source-grounded objective check for every requested lesson check slot.

{{check_slots}}
{{page_content}}
{{existing_items}}
{{? lesson_feedback}}

Return one JSON array inside an items tag. Every entry must copy its slot, kp_id and target_index from
one requested slot. Its keypoints must include target_index and may contain only indices represented by
that slot's taught list. The question must actually require the target keypoint to solve, while requiring
no concept listed under later. Include type, difficulty, stem, answer, solution, variant_of, and two
non-leaking fallback_hints keyed "1" and "2". Use an objectively gradable type: choice, multi, numeric,
or short. Choice options use an array of objects with key and text. Do not repeat an existing item.
Use integer difficulty 1, 2, or 3.
Set variant_of to null for a normal slot. If the slot specifies variant_of, copy that exact ID and
use the same reasoning pattern as variant_stem with different values, evidence, or circumstances.
Never copy an existing stem verbatim or with only quote/punctuation tweaks; change the concrete
numbers, names, times, locations, or situation details so each variant is genuinely fresh.
For reading or language content, prefer a single factual choice or an exact short answer of one
word or phrase. Ask for a concrete decision in a new case. In the stem give the observations or
relevant source facts needed to make that decision. Any quoted premise must leave the answer to be
inferred by applying the target rule. Keep the target rule's conditions and exceptions, but do not
state the conclusion for the new case or turn the question into copying the quoted words.
Avoid open interpretations, whole-sentence paraphrases and asking only for yes or no.
For a quantitative rule, use a different input from the accompanying worked example.
Write every stem so it can be solved without seeing its answer, solution, options, or other questions;
prefer numeric questions when the source makes that appropriate.
The independent verifier receives ONLY the stem text (never the textbook, passage, announcement,
recording, or choice options). Always quote or state every required sentence, rule, condition, time,
or value directly inside the stem itself; never refer to "the passage", "the text", "the announcement",
"the rule above", or "the recording" without quoting the exact facts inside the stem.
Set choice answer to one existing option key such as "B", multi answer to an array of option keys,
and numeric answer to an unadorned number or reduced fraction. Use a concrete exact answer for short.
If the answer of a numeric question has a unit, name the unit in the stem and give only the number as the answer.
Before submitting, solve from the stem alone. For each choice item, check that exactly one option
matches that result and its key is the answer. State the resulting value or option text in the solution.
Keep each fresh case inside the taught scope and distinct from the worked examples. Make every time, sequence, or factual reference unambiguous from the stem alone, and for variant slots use a genuinely fresh situation rather than a near-copy of the base scenario. When diagnostic feedback is provided for a failed slot, address that specific rejection reason without reusing the rejected stem.
Every result is independently checked for its dependencies, solved, and discarded unless both checks
succeed. Use only the supplied sources. Output no prose outside the required tag.
