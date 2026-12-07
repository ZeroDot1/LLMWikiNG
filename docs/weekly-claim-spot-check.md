# Weekly Manual and Agent-Assisted Claim Spot-Check

## What this checks

Once per ISO week, LLMWikiNG selects up to five source-backed pages at random across all wikis. A person or an MCP-capable agent compares at least one material, verifiable claim per selected page with its archived original. The result is a small sample of observed agreement and unflagged mismatches.

Claim review reports are created by people or agents; LLMWikiNG does not automatically detect semantic contradictions. This sample can show mismatches that had no relevant review report when the sample was created. It does not measure an automated detector's false-negative rate and cannot establish a reliable corpus-wide error rate.

## Background and persistence

The application starts a bounded background worker that checks the current ISO week every six hours. It reads page metadata outside the request loop, uses reservoir sampling to keep selection memory bounded, and saves one batch per week in data/source_spot_checks.sqlite3. SQLite's unique week key and reservation transaction prevent duplicate batches across app workers. Failed batch creation is logged and retried on a later cycle. Page requests remain available while the sample is being prepared.

The eligible population consists of OKF concepts with at least one source record whose resource resolves to a readable file inside the installation's raw source archive and is no larger than 50 MiB. Pages already in the Claim review queue remain eligible; the selection does not come from that queue. A sample item snapshots up to 25 archived source records and related review IDs so the reviewer can distinguish a pre-existing claim report from one created during sampling. If a concept has more archived sources, use its full page metadata to find additional relevant originals.

Keep data/source_spot_checks.sqlite3 with persistent application data when replacing a container. Do not copy real page identifiers, source details, findings, or database files into the public source repository.

## Web UI procedure

1. Open **Weekly spot-check** at /sources/spot-check. The page shows the current week, the eligible population size, the selected pages, archived-source links, and review IDs present when selection occurred.
2. Read the page and open the archived original. Compare at least one material claim directly with the original. Do not infer support from a title, summary, URL, or another agent's result.
3. Select one result for the checked claim:
   - **Supported by source** when the original supports the checked claim.
   - **Mismatch — already flagged** only when a report that existed at sample creation concerns this same claim. Include that report ID.
   - **Mismatch — not previously flagged** when the original materially conflicts with the claim and no relevant earlier report existed. Enter the exact claim, explain the conflict, and attach source IDs from the sample. Saving also opens an evidence-linked item in Claim review.
   - **Inconclusive** when the original is missing, ambiguous, inaccessible, or does not cover the claim.
4. Record a short claim locator and concise notes. Do not rewrite claim content or resolve reports during the measurement. Saving a newly found mismatch intentionally adds source-review metadata; reconcile it separately through Claim review.
5. Review the displayed raw counts. The page shows sample-only shares and labels them as such. An inconclusive result is not a pass.

## Agent-assisted procedure

The Web UI displays the prompt directly and provides a copy button. It warns that an agent can misread a source, miss an error, or report a mismatch unsupported by the original. Treat agent results as provisional and ask a human to inspect the original before relying on them.

An agent can also call the MCP prompt /weekly-claim-spot-check. Its tools are okf_list_weekly_claim_spot_check and okf_record_weekly_claim_spot_check. To inspect evidence, the MCP identity needs wiki_read and raw_sources permissions. wiki_write is needed when recording an unflagged mismatch because that action opens a source review on the page. Agent-created records use an agent actor and are not represented as human verification.

The prompt instructs the agent to read the full concept and archived original, compare directly, check whether any pre-existing review concerns the same statement, record one outcome per sample item, and leave ambiguous cases inconclusive. For a newly observed mismatch, it requires the exact claim, explanation, and source IDs from that sample item. It prohibits claim-content edits and review resolution during sampling. Recording a mismatch intentionally adds review metadata to open a follow-up item.

## REST API

- Read the current week: GET /api/v1/sources/spot-checks/current
- Read a prior batch: GET /api/v1/sources/spot-checks/current?week=YYYY-Www
- Record a result: POST /api/v1/sources/spot-checks/{item_id}/result

Reads require an authenticated API key or session. Recording requires a write-scoped API key or an editor/admin session. The JSON body accepts outcome, claim_locator, notes, existing_review_id, claim, reason, and source_ids. For mismatch_unflagged, claim, reason, and source_ids are required. The source IDs must belong to the selected page's archived source records. Recording a new mismatch also creates a normal open source-review report.

Example request body for a newly observed mismatch:

    {
      "outcome": "mismatch_unflagged",
      "claim_locator": "Section 2, second paragraph",
      "claim": "The original claim that conflicts with the archived source.",
      "reason": "The archived source covers a different date range.",
      "source_ids": ["source-abc123"],
      "notes": "Human confirmation still required."
    }

For an already flagged mismatch, submit outcome mismatch_already_flagged, the exact existing_review_id, and claim_locator. Supported and inconclusive results need claim_locator; notes are optional.

## Interpreting the sample

The application reports:

- **Observed unflagged-mismatch share:** mismatch_unflagged divided by all conclusive outcomes (supported, mismatch_already_flagged, and mismatch_unflagged).
- **Share of observed mismatches that were unflagged:** mismatch_unflagged divided by all observed mismatches (mismatch_already_flagged plus mismatch_unflagged).

The denominators exclude inconclusive pages. If a denominator is zero, the share is omitted. Always report the counts and the sample week with the shares. Five pages are too few to make a statistically reliable estimate for a large or changing wiki. Compare weeks only when the population and review method are sufficiently similar; do not combine unlike samples into an asserted accuracy rate.

## Copyable record summary

For external operational reporting, keep the week, eligible population count, sample size, each wiki/concept ID, source IDs, review IDs that existed at sample creation, checked claim locator, outcome, reviewer actor, follow-up, and raw outcome counts. Store that record in an access-controlled operational location. Avoid copying source passages or sensitive claims unless organizational policy permits it.
