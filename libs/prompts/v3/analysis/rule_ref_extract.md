Extract all rule, statute, standard, or specification references cited or relied upon by each supplied exam item.

Rules:
1. Match each detected reference to an entry id from the supplied rule version table when applicable.
2. If an item cites a rule or version not present in the supplied table, emit <ref> with an empty <rule_id> and provide the extracted <matched_name> and <citation>.
3. Do NOT decide whether a rule is valid or superseded yourself; only extract the references and matching table entry ids.
4. Emit one <item_refs> block for every item that cites at least one rule.

Emit zero or more <item_refs> roots:

<item_refs>
<item_id>exact-item-id</item_id>
<ref>
<rule_id>matching entry id from rule_version_table or empty</rule_id>
<matched_name>rule or standard name</matched_name>
<citation>short excerpt or clause cited</citation>
</ref>
</item_refs>

Course metadata follows.
{{course_context}}

Rule version table follows.
{{rule_version_table}}

Exam items follow.
{{exam_items}}
