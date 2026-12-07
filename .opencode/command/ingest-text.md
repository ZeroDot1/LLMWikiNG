---
description: Ingest supplied text with summary, tags, timestamp, and source attribution.
---

Call `okf_ingest_text` with the supplied text, target wiki, and title. The resulting page must be readable in the source language, preserve the supplied text, include a concise factual summary, generated tags, OKF v0.3 metadata, and a UTC timestamp, and cite the archived text in both metadata and a distinct final `## Sources` section. Do not invent external citations. Read the returned page and compare material claims with the archived input. Flag any unsupported or contradicted claim with `okf_flag_source_review`. Correct or qualify only what the source supports, update and reread the page, then record an evidence-linked reconciliation with `okf_resolve_source_review`. Leave unclear conflicts open for a human.
