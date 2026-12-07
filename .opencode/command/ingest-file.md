---
description: Ingest a local server file and verify its source archive citation.
---

Call `okf_ingest_file` for the server-local path and target wiki. The resulting page must be readable in the source language and include a concise factual summary, generated tags, OKF v0.3 metadata, UTC timestamp, and source metadata plus a distinct final `## Sources` section. Keep the archived original unchanged. Read the returned page and original using `okf_read_concept` and `okf_read_raw`; compare material claims with the source. Flag discrepancies with `okf_flag_source_review`; reconcile only with evidence, update/read back the page, and record source IDs with `okf_resolve_source_review`. Leave ambiguous or conflicting evidence open for a human. Never invent sources.
