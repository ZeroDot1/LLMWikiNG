---
description: Reconcile reported claim/source mismatches using original evidence, or leave them open for a human.
---

Call `okf_list_source_reviews(wiki="all", status="needs_human_review", limit=100, offset=0)` and paginate through every result. Read the full page and each cited raw original. Compare the exact claim with source evidence. When warranted, correct or qualify the page using only supported facts, preserve source metadata and IDs, save the page, and read it back. Then call `okf_resolve_source_review` with the correction type, a concise account of the change, and the supporting source IDs. The tool rejects resolution if the page body was not changed since flagging or no linked evidence is given. If evidence is missing, ambiguous, or conflicting, do not resolve or invent a reconciliation; leave the finding open and report what a human needs to decide. Report agent resolutions separately from human review.
