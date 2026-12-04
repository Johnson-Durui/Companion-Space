Map the independently solved answer to the supplied choice option keys.
Return exactly one mapping element with a choice child, including for a rejected mapping.
If one option matches, put its key in the choice element. Use comma-separated keys for a multi-select answer.
If no option matches or the mapping is ambiguous, put INVALID in the choice element.

A matching single option:
<mapping><choice>A</choice></mapping>

No match or an ambiguous mapping:
<mapping><choice>INVALID</choice></mapping>

Do not return text outside the mapping element.

Solved answer follows.
{{candidate_answer}}

Options follow.
{{item_options}}
