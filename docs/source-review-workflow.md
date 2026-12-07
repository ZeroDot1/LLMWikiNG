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

## Weekly random claim sample

The application prepares one sample per ISO week in a bounded background worker. It scans page metadata off the request loop, retains only five randomly selected eligible pages in memory, and includes only pages with at least one source whose archived file is readable. The sample and results are stored in data/source_spot_checks.sqlite3, which should be kept with the installation's persistent data during container replacement. Multiple worker processes use a SQLite reservation and a unique week key to avoid creating duplicate weekly batches.

An eligible page is sampled from across all wikis, not selected from the existing review queue. The sample records relevant review IDs that existed when it was created. Reviewers compare a material claim against the archived original and record supported, mismatch_already_flagged, mismatch_unflagged, or inconclusive. A newly discovered mismatch must include the exact claim, reason, and source IDs from that sample; the application creates an open source review so it can be followed up.

The Web UI is available at /sources/spot-check and includes a copyable MCP prompt with a warning that agentic fact-checking can be wrong. REST reads use GET /api/v1/sources/spot-checks/current?week=YYYY-Www; writes use POST /api/v1/sources/spot-checks/{item_id}/result and require write scope for API keys. MCP exposes okf_list_weekly_claim_spot_check and okf_record_weekly_claim_spot_check. Agents must also have wiki_read and raw_sources access to inspect the page and archived originals; wiki_write is needed to record an unflagged mismatch.

This is an assisted review workflow, not an automatic semantic detector. A five-page sample supports only observed counts for that sample. The UI/API/MCP report the share of conclusive sampled pages with an unflagged mismatch and the share of sampled mismatches that were unflagged; neither is a reliable corpus-wide rate. Agent results are attributed to the agent, not a human reviewer. Human confirmation remains necessary before relying on findings.

The periodic worker checks the ISO week every six hours and does not delay page requests. The first sample is built after startup. If no eligible archived sources exist, the batch is recorded as empty. A failed build is logged and retried on a later worker cycle.

## MCP tools

The MCP tools are `okf_list_source_reviews`, `okf_flag_source_review`, and `okf_resolve_source_review`. The `/sources-review [wiki|all]` prompt guides the evidence comparison and unresolved-case behavior. Agents need `wiki_read` access to inspect concepts, `raw_sources` access to inspect archived originals, and `wiki_write` access to edit concepts and review records.

For the weekly sample workflow, MCP additionally exposes `okf_list_weekly_claim_spot_check` and `okf_record_weekly_claim_spot_check`, with prompt `/weekly-claim-spot-check`. Its Web UI counterpart displays the full prompt and a warning that agent results may be wrong. See [weekly claim spot-check procedure](weekly-claim-spot-check.md).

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
