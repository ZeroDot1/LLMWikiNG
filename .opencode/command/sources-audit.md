---
description: Audit source attribution across every wiki and repair only evidence-backed gaps.
---

Call `okf_audit_sources(wiki="all", limit=100, offset=0)` and paginate until all pages are reviewed. For each page with status `missing`, `missing_metadata`, or `missing_footer`, read the full concept and inspect matching raw originals with `okf_list_raw` and `okf_read_raw`. Preserve exact existing Sources links and every verified source; update through `okf_update_page_sources`. Never invent or infer a citation from a title. Leave pages without recoverable sources unchanged and report them as unresolved. Re-run the complete audit and report status counts, updated pages, unresolved pages, and errors.
