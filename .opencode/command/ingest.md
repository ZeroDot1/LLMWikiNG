---
description: Process pending source files and verify their resulting pages.
---

Call `okf_list_pending` for the target wiki, then `okf_process_pending`. For every returned page slug, call `okf_read_concept` and confirm a readable summary, generated tags, OKF v0.3 metadata, a UTC ingestion timestamp, source metadata, and a distinct final `## Sources` block. Read each cited raw archive with `okf_read_raw` and compare material claims with the original. Flag unsupported or contradicted claims using `okf_flag_source_review`; correct or qualify only what the original supports, update and reread the page, then record the evidence-linked resolution using `okf_resolve_source_review`. If evidence is unclear or conflicting, leave the finding open for a human. Never invent sources or claim an agent resolution was human-reviewed.
