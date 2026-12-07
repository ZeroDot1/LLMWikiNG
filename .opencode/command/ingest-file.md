---
description: Ingest a local server file and verify its source archive citation.
---

Call `okf_ingest_file` for the server-local path and target wiki. The resulting page must be readable in the source language and include a concise factual summary, generated tags, OKF v0.3 metadata, UTC timestamp, and source metadata plus a distinct final `## Sources` section. Keep the archived original unchanged. Read the returned slug with `okf_read_concept`; use `okf_read_raw` to verify the archived citation when needed. Never invent sources.
