# Claim and source review workflow

This document describes how administrators and agents record and reconcile a reported mismatch between a wiki claim and its cited evidence. It complements the structural source coverage audit: that audit detects missing source metadata or a missing final `## Sources` section, but it does not judge whether claims are true.

## What the workflow records

Each page can store multiple review records in its OKF `source_reviews` extension field. A record includes:

- a stable review ID and status (`needs_human_review` or `resolved`),
- the exact claim and the reason it needs checking,
- source IDs associated with the report,
- UTC timestamps and the actor that flagged or resolved it,
- for a resolution, the correction type, explanation, and supporting source IDs.

Records remain in the page frontmatter after resolution so the decision is auditable. Source IDs must resolve to source records on that page. Resolving a record also requires at least one evidence source and a change to the page content or source metadata after the report was opened. The service does not check whether that change is factually correct.

## Agent procedure

1. List open reports across all wikis and paginate until the queue is exhausted.
2. Read the full wiki page and each cited original. Treat page summaries and generated text as claims to check, not as evidence.
3. Compare the exact flagged statement to the source. Keep supported statements; correct only the part contradicted by evidence, or qualify it to reflect the source's scope, date, and uncertainty. Preserve valid source entries and cite the relevant source ID near the claim when practical.
4. If the original is unavailable, ambiguous, or contradicted by credible sources, leave the finding open. Explain the missing evidence or disagreement. Do not select a convenient source, invent support, or state a stronger conclusion than the sources allow.
5. For a supported correction or qualification, update the page, read it back, and record the resolution with the source IDs that support the edit. Report agent actions separately from human review.

An agent's resolution is a recorded evidence-linked action, not proof that every page claim is correct and not a human approval. Reports are created when a person or agent flags them; the system does not automatically discover all semantic contradictions.

## MCP tools

The MCP tools are `okf_list_source_reviews`, `okf_flag_source_review`, and `okf_resolve_source_review`. The `/sources-review [wiki|all]` prompt guides the evidence comparison and unresolved-case behavior. Agents need `wiki_read` access to inspect concepts, `raw_sources` access to inspect archived originals, and `wiki_write` access to edit concepts and review records.

Example sequence:

```text
okf_list_source_reviews(wiki="all", status="needs_human_review", limit=100, offset=0)
okf_read_concept(wiki="research", slug="example-page")
okf_read_raw(filename="research/original-source.html")
# Update the page using only supported evidence, then read it back.
okf_resolve_source_review(
  wiki="research",
  slug="example-page",
  review_id="review-0123456789abcdef",
  resolution_type="qualified",
  resolution="Narrowed the statement to the dates and population supported by the cited report.",
  source_ids=["source-abc123"]
)
```

For conflicting evidence, do not call the resolver. Return the review ID, both source IDs, the conflicting statements, and what a human needs to decide.

## REST API

All endpoints require an API key. Writes require the key's `write` scope.

List findings:

```http
GET /api/v1/sources/reviews?wiki=all&status=needs_human_review&limit=100&offset=0
```

Flag a claim:

```http
POST /api/v1/wikis/research/pages/example-page/source-reviews
Content-Type: application/json

{
  "claim": "The report covers every regional office.",
  "reason": "The cited source appears to cover only three offices.",
  "source_ids": ["source-abc123"]
}
```

Record a reconciliation after changing the page and reading it back:

```http
PATCH /api/v1/wikis/research/pages/example-page/source-reviews/review-0123456789abcdef
Content-Type: application/json

{
  "resolution_type": "qualified",
  "resolution": "Limited the statement to the three offices listed in the cited report.",
  "source_ids": ["source-abc123"]
}
```

Allowed resolution types are `corrected`, `qualified`, and `source_updated`. The API does not edit the page as part of the resolution call; page edits and review recording are separate actions.

## Web UI

Authenticated users can open **Claim review** from the sidebar or visit `/sources/review`. Filter by wiki and status, open a page or source, and use the form to record a reconciliation only after updating the page. A report that cannot be resolved from evidence should remain in the open queue; describe that uncertainty for a human reviewer instead of forcing a resolution.

## OKF interoperability

`source_reviews` is an application extension field in page YAML frontmatter. Preserve it when editing a page. Keep standard OKF source metadata intact and use its source IDs; never replace a source's identity merely to make a review pass. For inline claim attribution, OKF-compatible Markdown footnotes can associate a claim with a source ID, for example:

```markdown
The report lists three offices as participants.[^source-abc123]

[^source-abc123]: /raw/research/original-source.html
```

The source ID/reference must correspond to the page's actual source record. A footnote is a navigation aid; it does not itself establish that the source supports the claim.
