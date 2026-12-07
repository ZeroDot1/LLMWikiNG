---
description: Process pending source files and verify their resulting pages.
---

Call `okf_list_pending` for the target wiki, then `okf_process_pending`. For every returned page slug, call `okf_read_concept` and confirm a readable summary, generated tags, OKF v0.3 metadata, a UTC ingestion timestamp, source metadata, and a distinct final `## Sources` block. Read each cited raw archive with `okf_read_raw` when citation relevance needs verification. Never invent or guess sources. Repair missing citations only from evidence and report pages that remain unresolved.
