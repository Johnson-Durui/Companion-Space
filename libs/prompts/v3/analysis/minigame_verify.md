Independently solve the candidate classroom mini-game from its public student-facing specification only. Do not assume any hidden reference answer. Preserve strict logical, mathematical, or source-grounded accuracy. If the game is ambiguous, has multiple valid solutions, lacks a clear criterion, or is malformed, set valid to false.

{{ minigame_candidate }}

Return exactly one <verify> block with a JSON object inside <solution> matching the game's mechanic:
- For "concept_match": {"pairs": {"<left_id>": "<right_id>", ...}} covering every left_items entry.
- For "sequence_order": {"ordered_ids": ["<step_id>", ...]} listing all step IDs in the unique valid order.
- For "bucket_sort": {"assignments": {"<card_id>": "<bucket_id>", ...}} assigning every card ID to one bucket ID.
- For "spot_error": {"error_line_id": "<line_id>", "fix_key": "<fix_key>"} identifying the single flawed line and the single valid fix.

<verify>
<solution>{"...": "..."}</solution>
<confidence>high|medium|low</confidence>
<valid>true|false</valid>
<reason>short verification reason</reason>
</verify>
