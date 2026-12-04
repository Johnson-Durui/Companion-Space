Inspect the question and check_slot strictly step by step.
1. <asked>: Copy ONLY the final question sentence from question.stem verbatim (do not add unasked background details from earlier sentences).
2. <steps>: State concisely the exact minimum operation and essential qualifiers (such as date, time, or conditions) needed to answer <asked> (ignore incidental stem facts not needed to answer <asked>).
3. <target_compare>: In one concise sentence, compare <asked> and <steps> against check_slot.target. State whether answering <asked> via <steps> actually requires check_slot.target (not an unasked detail mentioned in passing, and not contradicted by <steps>). Conclude MATCH or MISMATCH.
4. <requires_target>: Output true ONLY if <target_compare> concludes MATCH; if MISMATCH or uncertain, output false.
5. <later_compare>: In one concise sentence, check whether answering <asked> via <steps> requires ANY item in check_slot.later. Conclude USES_LATER or NONE.
6. <uses_later>: Output true if <later_compare> concludes USES_LATER or uncertain; output false ONLY if NONE.
If check_slot includes variant_stem, also emit:
7. <variant_base_asked>: Copy ONLY the final question sentence from check_slot.variant_stem.
8. <variant_compare>: In one concise sentence, compare <asked> against <variant_base_asked>. Do BOTH questions ask for the same kind of quantity or fact using the same reasoning pattern on a different input? Conclude SAME or DIFFERENT.
9. <same_pattern>: Output true ONLY if <variant_compare> concludes SAME; otherwise false.

{{check_slot}}
{{item_context}}

Output only the single <scope> block with no extra prose.
