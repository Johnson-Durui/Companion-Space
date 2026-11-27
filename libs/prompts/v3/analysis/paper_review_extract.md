Extract every question, score, student result, and optional suggested error category from the supplied graded exam paper content.

Rules:
1. Preserve each question number, stem, options (if any), reference answer, student answer, full score, and earned score as faithfully as possible.
2. Mark <is_correct> as true, false, or unknown based strictly on visible grading marks or score comparison.
3. For incorrect items only, suggest one error category from: concept, calculation, reading, method, careless, time. Leave <suggested_error_category> empty for correct items or when uncertain.
4. Map each item to at most one opaque knowledge point key from the supplied candidates using <kp>. Leave <kp> empty when no candidate applies.
5. Do not invent scores or questions not present in the supplied paper content.

Emit exactly one <paper_review> root:

<paper_review>
<total_score>number or empty</total_score>
<earned_score>number or empty</earned_score>
<review_item>
<item_no>question number</item_no>
<type>choice|multi|numeric|short|explain|steps</type>
<stem>question stem</stem>
<option><key>A</key><text>option text</text></option>
<reference_answer>reference answer or empty</reference_answer>
<student_answer>student answer or empty</student_answer>
<solution>solution explanation or empty</solution>
<score>full points for this item or empty</score>
<earned_score>earned points for this item or empty</earned_score>
<is_correct>true|false|unknown</is_correct>
<suggested_error_category>concept|calculation|reading|method|careless|time or empty</suggested_error_category>
<kp>candidate key or empty</kp>
</review_item>
</paper_review>

Course metadata follows.
{{course_context}}

Knowledge point candidates follow.
{{knowledge_candidates}}

Graded paper content follows.
{{paper_content}}
