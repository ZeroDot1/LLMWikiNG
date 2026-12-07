---
description: Ingest supplied text with summary, tags, timestamp, and source attribution.
---

Call `okf_ingest_text` with the supplied text, target wiki, and title. The resulting page must be readable in the source language, preserve the supplied text, include a concise factual summary, generated tags, OKF v0.3 metadata, and a UTC timestamp, and cite the archived text in both metadata and a distinct final `## Sources` section. Do not invent external citations. Read the returned slug with `okf_read_concept` and verify those fields.
