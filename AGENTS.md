# LLMWikiNG agent workflow

## Use LLMWikiNG as project knowledge

- Before every project task, search the connected LLMWikiNG MCP for the relevant architecture, OKF, Python/runtime, and performance notes. Read the source concepts behind important findings; do not rely on search snippets alone.
- Treat the `dev` wiki as the running engineering record. After investigations, code changes, measurements, or decisions, write an OKF concept there with the evidence, environment, exact scope, result, limits, and related commits. Do not include secrets or user data.
- Use existing wiki measurements as baselines, then repeat comparable measurements before and after a performance change. Record neutral and negative results too. Never describe a synthetic/local benchmark as a production, NAS, concurrent-user, or petabyte-scale result.
- If MCP access is unavailable, state that explicitly and continue only with evidence available in the repository; do not imply that the wiki was consulted or updated.

## Maintain the wiki as accumulated knowledge

- Treat archived raw sources as the source of truth. Ingest workflows may read and transform a copy, but must not silently rewrite the archived original. Deletion or retention changes must remain explicit and auditable.
- For an ingested source, read it, write a concise human-readable synthesis with provenance, search for related concepts, and update or link those concepts when the source provides evidence. Preserve conflicting claims with their sources and dates; do not silently replace an older claim.
- Queries should use Matrix/wiki search and then read the supporting concepts before synthesizing an answer. Persist useful conclusions when they add durable project knowledge.
- Combine deterministic lint with semantic review for contradictions, stale claims, orphan concepts, missing links, and unanswered knowledge gaps. Report which findings are automated and which are reviewer judgments.
- Verify that synchronization has refreshed the generated index and chronological log after writes. The index is useful for progressive disclosure at moderate size; it is not the storage or retrieval plan for petabyte-scale corpora.

## OKF and implementation rules

- New concepts use the current OKF version and a non-empty `type`; preserve unknown producer fields and tolerate unknown concept types when consuming documents.
- Validate reserved `index.md` and `log.md` files according to their bundle scope. Keep links, source provenance, generated/verified actors, and timestamps machine-readable where available.
- Keep Web UI, REST API, and MCP behavior aligned. Prefer bounded asynchronous work and streaming for large inputs; measure memory as well as latency.
- Do not claim multi-petabyte capacity from microbenchmarks. Record remaining scaling limits and identify the metadata, index, pagination, and storage components that still grow with corpus size.

## Reference workflow

The `dev` concept `llm-wiki` records the source pattern for persistent, interlinked knowledge. LLMWikiNG extends that pattern with OKF, multi-wiki storage, Matrix search, Web UI, REST API, MCP, access control, and bounded asynchronous operations. Apply the useful workflow ideas through those existing interfaces rather than replacing them with a smaller single-user design.
