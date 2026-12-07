---
description: Import a public webpage with original URL and archived-copy citations.
---

Call `okf_ingest_url` for the public webpage and target wiki. Preserve the submitted URL, final redirected URL, and archived original as separate sources when applicable. The resulting page must include a concise readable summary, generated tags, OKF v0.3 metadata, UTC timestamp, and a distinct final `## Sources` section. The web importer uses a deterministic summary and does not require an LLM. Read the archived original and compare material claims. Flag mismatches with `okf_flag_source_review`; correct/qualify only supported points, update and reread the page, then record evidence IDs with `okf_resolve_source_review`. Keep uncertain conflicts open for a human and never invent citations.
