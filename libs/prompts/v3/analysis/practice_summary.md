Synthesize study insights from the supplied practice questions and deterministic coverage statistics.

Rules:
1. Identify reusable cross-item solution methods ("multiple problems, one method") and recurring error traps observed across the supplied practice items.
2. Every <method> and every <trap> MUST cite one or more exact item identifiers from the supplied practice items using <item_id> tags. Never invent item identifiers.
3. Do NOT output exam topic predictions, future exam probabilities, or exam weight recommendations.
4. Keep the overview factual and concise (at most 200 characters).

Emit exactly one <summary> root:

<summary>
<overview>brief factual summary of practice coverage and focus</overview>
<method>
<title>method title</title>
<description>how the shared method applies across the cited items</description>
<item_id>exact-item-id-1</item_id>
<item_id>exact-item-id-2</item_id>
</method>
<trap>
<title>error trap title</title>
<description>common mistake pattern observed in the cited items</description>
<item_id>exact-item-id-1</item_id>
</trap>
</summary>

Course metadata follows.
{{course_context}}

Deterministic practice statistics follow.
{{practice_stats}}

Practice items follow.
{{practice_items}}
