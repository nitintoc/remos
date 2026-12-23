# 0002 Every role may approve, for now

Date: 2026-12-22. Decided by: product owner. Replaces assumption 6 in section 2.

**Decision.** A new shop gets approval rules that let every role (owner, estimator, purchasing, member) approve every action kind, with no money limit.

**Unchanged.** Rule 2 holds: anything leaving the shop still needs a person's approval. Approval still covers exact content (rule 3). The gate still checks the rules server-side, so restricting roles or adding limits later is a settings change, not a code change. `approval_rules` and `max_amount` stay in the schema.
