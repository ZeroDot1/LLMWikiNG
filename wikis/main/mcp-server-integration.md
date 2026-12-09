---
type: Reference
title: "LLMWikiNG MCP Server — Integration & Tool Reference"
description: "Guide to connecting the LLMWikiNG MCP (Model Context Protocol) server to Antigravity agy, Claude Desktop, Cursor, OpenCode, and other agents, with the current tool reference. Replace the example host/keys with your own."
tags: [mcp, okf, opencode, agy, integration, reference, ai-agent]
generated:
  by: codex/documentation
  at: 2026-12-09T11:21:47Z
status: stable
---

# LLMWikiNG MCP Server — Integration & Tool Reference

This page explains exactly how to connect the LLMWikiNG **MCP (Model Context Protocol)** server to AI coding agents such as **Antigravity `agy`**, **Claude Desktop**, **Cursor**, **OpenCode**, and any other MCP-compatible client. It includes the current reference for all **61 registered MCP tools** and all **55 server prompts**. Query `tools/list` and `prompts/list` on your deployed server to confirm its live catalog.

LLMWikiNG reads and writes concepts using **Open Knowledge Format (OKF v0.3)**: human-readable Markdown with YAML 1.2 frontmatter. Reserved `index.md` and `log.md` files follow their own rules, and legacy unversioned/v0.2 bundles remain supported.

> [!NOTE]
> **Placeholders in this guide:** Replace `<host>:<port>` with your server's address and `X-MCP-Key` / `X-API-Key` with your own credentials. The example values shown here are **illustrative only** — never paste real keys into a wiki page that others can read.

---

## Inhaltsverzeichnis

1. [What the MCP server gives your agent](#1-what-the-mcp-server-gives-your-agent)
2. [Prerequisites](#2-prerequisites)
3. [Connect Antigravity `agy` (and Antigravity IDE)](#3-connect-antigravity-agy-and-antigravity-ide)
4. [Connect Claude Desktop](#4-connect-claude-desktop)
5. [Connect Cursor (and other SSE clients)](#5-connect-cursor-and-other-sse-clients)
6. [Copy-paste "self-configuration" prompt](#6-copy-paste-self-configuration-prompt)
7. [How agents use the wiki automatically (workflows)](#7-how-agents-use-the-wiki-automatically-workflows)
8. [Full tool reference (62 tools)](#8-full-tool-reference-62-tools)
9. [OKF v0.3 page format](#9-okf-v03-page-format)
10. [MCP Prompts (56 prompts)](#10-mcp-prompts-56-prompts)
11. [Troubleshooting](#11-troubleshooting)

---

## 1. What the MCP server gives your agent

Once connected, your agent can:
*   **Read** any wiki page, raw source, or the knowledge graph.
*   **Write / update** pages in OKF format (with correct frontmatter).
*   **Search** the wiki (full-text via the Matrix index, FTS5).
*   **Ingest** text, files, and URLs into the wiki.
*   **Manage** wikis, users, API keys, and run system operations.

The agent does this by calling **MCP tools** over an **SSE** (Server-Sent Events) channel. You do not write HTTP code — you just configure the client once, and then talk to the wiki in natural language.

---

## 2. Prerequisites

1.  LLMWikiNG is running and reachable at its base path (default `/LLMWikiNG`). The MCP endpoints are:
    *   Streamable HTTP channel: `http://<host>:<port>/LLMWikiNG/mcp` (or via Tailscale Funnel: `https://zerodot1sllmwiking.<tailnet>.ts.net/LLMWikiNG/mcp`)
    *   SSE channel: `http://<host>:<port>/LLMWikiNG/mcp/sse` (or via Tailscale Funnel: `https://zerodot1sllmwiking.<tailnet>.ts.net/LLMWikiNG/mcp/sse`)
    *   Message channel: `http://<host>:<port>/LLMWikiNG/mcp/messages`
2.  You have two keys:
    *   **MCP Key** (`X-MCP-Key`) — set in `config.json` or generated per-user under *Settings → Keys → MCP Keys*.
    *   **API Key** (`X-API-Key`) — a user API key (create one under *Settings → Keys → API Keys*).
3.  The MCP server is enabled (`ENABLE_MCP_SERVER=true`, the default).
4.  **Remote AI Agent Access (Tailscale Funnel):** Enable Tailscale under *Settings ➜ Tailscale*, enter an Auth Key, set hostname to `zerodot1sllmwiking`, check *Funnel*, and click *Setup Everything*. Exposes the MCP server securely on the public internet with Tailscale HTTPS certificates.

> [!IMPORTANT]
> **Security:** Create a **dedicated low-privilege user + API key** for each agent instead of reusing the admin key. This isolates the agent's permissions and produces a clean, audited action log.

---

## 3. Connect Antigravity `agy` (and Antigravity IDE)

Both the `agy` CLI and the Antigravity IDE consume MCP servers from a configuration file. Use the **global** file `~/.gemini/config/mcp_config.json` (or workspace `.agents/mcp_config.json`).

Add the following config block (replace `<host>:<port>` and the keys with your own):

```json
{
  "mcpServers": {
    "llmwiking-okf": {
      "type": "sse",
      "url": "http://<host>:<port>/LLMWikiNG/mcp/sse",
      "headers": {
        "X-MCP-Key": "YOUR_MCP_KEY",
        "X-API-Key": "YOUR_API_KEY"
      }
    }
  }
}
```

### Wie du Remote-Slashcommands in `agy` nutzt:

Sobald die Konfiguration gespeichert ist, kann `agy` die **62 MCP-Tools** und **56 MCP-Prompts** vom Server abrufen. Welche Prompts als Slash-Commands angezeigt werden, hängt von der Client-Version ab:

1. **Intellisense / Autocomplete:** Tippe `/` in der `agy`-Interaktionszeile. `agy` zeigt dir das Autocomplete-Menü aller Remote-Commands an.
2. **Direkte Ausführung:**
   * `/wikis` ➜ Listet alle verfügbaren Wikis mit Statistiken auf.
   * `/search <suchbegriff>` ➜ Startet eine Volltext- und Semantik-Suche.
   * `/read <slug> [wiki]` ➜ Liest eine spezifische Wiki-Seite.
   * `/write <slug> <titel> <inhalt>` ➜ Erstellt oder aktualisiert eine Wiki-Seite.
   * `/ingest [wiki]` ➜ Verarbeitet alle ausstehenden Rohquellen im `raw/`-Ordner.
   * `/status` ➜ Zeigt den Server- und DB-Status an.
   * `/update` ➜ Prüft und führt System-Updates aus.
3. **Natürliche Sprache:** Alternativ kannst du in `agy` einfach in natürlicher Sprache nach Wiki-Informationen fragen (z. B. *"Füge die Notiz X in das Wiki Hörspiele ein"*). `agy` ruft das passende MCP Tool im Hintergrund automatisch auf.

---

## 4. Connect Claude Desktop

Claude Desktop reads MCP servers from its global config file.
*   **macOS:** `~/Library/Application Support/Claude/claude_desktop_config.json`
*   **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`

Add the following config block (replace `<host>:<port>` and the keys with your own):

```json
{
  "mcpServers": {
    "llmwiking-okf": {
      "type": "sse",
      "url": "http://<host>:<port>/LLMWikiNG/mcp/sse",
      "env": {
        "X-MCP-Key": "YOUR_MCP_KEY",
        "X-API-Key": "YOUR_API_KEY"
      }
    }
  }
}
```

---

## 5. Connect Cursor (and other SSE clients)

In Cursor: *Settings → Features → MCP → Add New MCP Server*.

| Field | Value |
| :--- | :--- |
| **Name** | `LLMWikiNG-OKF` |
| **Type** | `SSE` |
| **URL** | `http://<host>:<port>/LLMWikiNG/mcp/sse` |
| **Headers** | `{"X-MCP-Key": "YOUR_MCP_KEY", "X-API-Key": "YOUR_API_KEY"}` |

Any other MCP client that supports the `sse` transport uses the same configuration parameters.

---

## 6. Copy-paste "self-configuration" prompt

Paste this into your agent's chat so it configures itself (adjust the URL and keys as needed):

```text
Configure yourself to use the LLMWikiNG MCP server.
- Transport: SSE
- URL: http://<host>:<port>/LLMWikiNG/mcp/sse
- Send two headers with every request:
    X-MCP-Key: YOUR_MCP_KEY
    X-API-Key: YOUR_API_KEY
In Claude Desktop / agy add it under "mcpServers" in the configuration file.
Once connected, use the okf_* tools to read, search, write and ingest wiki pages in OKF v0.3 format.
```

---

## 7. How agents use the wiki automatically (workflows)

### 7.1 Read data from the wiki
An agent that needs project knowledge just asks in plain language:
> "What does our wiki say about the Rust deployment pipeline?"

The agent calls `okf_search({ query: "Rust deployment pipeline", wiki: "main" })` and then `okf_read_concept` on the best match. Because pages are Markdown, the agent can quote, summarize, or refactor based on them — and you can open the same file yourself.

### 7.2 Ingest a file, URL, or pasted text via a prompt
You do **not** need the terminal. Just tell the agent what to ingest:
> **Prompt A — file:**
> "Ingest the file `./notes/architecture.md` into the `main` wiki as a Concept page titled 'System Architecture'."

> **Prompt B — URL:**
> "Fetch https://docs.python.org/3/library/asyncio.html and ingest the content into the `main` wiki as a Reference page titled 'Python asyncio'."

> **Prompt C — pasted text:**
> "Take the following text and ingest it into the `main` wiki as a Concept page titled 'Meeting Notes 2026-07-19': <paste your text here>"

Under the hood, the agent uses `okf_ingest_text` for supplied text and `okf_ingest_url` for public webpages or writes a raw file and calls `okf_process_pending` (for batch ingestion). After ingesting, it runs `okf_system_sync` so the persistent Matrix search index and generated wiki index/log are synchronized.

### 7.3 Keep the wiki in sync
After any write or ingest, ask:
> "Sync the main wiki so the Matrix search index and generated wiki index/log are refreshed."

→ `okf_system_sync({ wiki: "main" })`.

---

## 8. Full tool reference (62 tools)

The server currently registers 62 MCP tools. This list is checked against the application registration; MCP clients can query `tools/list` for argument schemas and current server-provided descriptions.

| Tool | Description |
|------|-------------|
| `okf_list_wikis` | Lists all wikis with metadata |
| `okf_create_wiki` | Creates a new wiki (updates metadata if slug exists) |
| `okf_update_wiki` | Edits name/description/slug of a wiki |
| `okf_delete_wiki` | Deletes a wiki (except main) |
| `okf_list_pages` | Lists all pages in a wiki (supports type filtering and pagination) |
| `okf_read_concept` | Reads an OKF concept (frontmatter + markdown) |
| `okf_write_concept` | Creates/updates an OKF concept |
| `okf_delete_page` | Deletes a wiki page |
| `okf_delete_raw` | Deletes an archived raw source file |
| `okf_export_page` | Exports a page to output_docs/ |
| `okf_list_pending` | Lists raw sources waiting for ingest |
| `okf_process_pending` | Processes all pending raw sources |
| `okf_ingest_text` | Ingests raw text into a wiki |
| `okf_ingest_file` | Ingests Markdown, text, HTML, PDF, or EPUB from a local path |
| `okf_ingest_url` | Fetches and ingests a webpage without requiring an LLM; preserves URL and archived original as sources |
| `okf_list_pages_without_sources` | Finds pages missing source metadata or the final Sources section across wikis |
| `okf_audit_sources` | Audits every eligible page and returns complete/incomplete counts plus paginated source records |
| `okf_update_page_sources` | Updates multiple source references on an existing page |
| `okf_list_source_reviews` | Lists open or resolved claim/source discrepancies across one or all wikis |
| `okf_flag_source_review` | Records a specific claim/source mismatch with its reason and source IDs |
| `okf_resolve_source_review` | Records an evidence-linked correction after the page has been updated and read back |
| `okf_list_weekly_claim_spot_check` | Reads the current or historical weekly random sample and its recorded outcomes |
| `okf_record_weekly_claim_spot_check` | Records an agent result; newly observed unflagged mismatches open a Claim review item |
| `okf_search` | Full-text search across wiki pages |
| `okf_context_pack` | Builds a bounded, source-attributed context from Matrix/FTS-ranked pages; avoids full-graph traversal |
| `okf_matrix_search` | Searches the persistent Matrix full-text index |
| `okf_matrix_ingest` | Adds or updates a document directly in the Matrix index |
| `okf_wiki_stats` | Shows wiki statistics |
| `okf_graph` | Visualizes the knowledge graph |
| `okf_lint` | Runs a wiki health check (orphans, tag checks, word count, and cross-linking suggestions) |
| `okf_maintenance_audit_status` | Reads the latest persisted daily all-wiki structural and source-freshness audit |
| `okf_list_tags` | Lists tags used in a wiki |
| `okf_read_raw` | Reads a raw source from raw/ |
| `okf_list_raw` | Lists all raw source files |
| `okf_system_status` | Shows system status |
| `okf_system_sync` | Synchronizes wikis |
| `okf_audit_logs` | Shows system audit logs (supports pagination via limit/offset) |
| `okf_cache_stats` | Shows cache statistics |
| `okf_cache_clear` | Clears the cache |
| `okf_list_users` | Lists all users |
| `okf_create_user` | Creates a user |
| `okf_update_user` | Edits a user (name, password, role, active status) |
| `okf_delete_user` | Deletes a user |
| `okf_list_api_keys` | Lists all API keys |
| `okf_create_api_key` | Creates an API key |
| `okf_delete_api_key` | Deletes an API key |
| `okf_list_mcp_keys` | Lists all per-user MCP keys |
| `okf_create_mcp_key` | Creates a per-user MCP key with tool permissions |
| `okf_delete_mcp_key` | Deletes a per-user MCP key |
| `okf_list_backups` | Lists available server backups |
| `okf_create_backup` | Creates a new server backup |
| `okf_restore_backup` | Restores a server backup |
| `okf_check_update` | Checks for update via Git |
| `okf_run_update` | Runs the system update |
| `okf_run_update_stream` | Runs an update and streams progress events |
| `okf_tailscale_status` | Shows Tailscale status & configuration |
| `okf_tailscale_save` | Saves the Tailscale configuration |
| `okf_tailscale_setup` | Runs the Tailscale one-click setup (up + serve/funnel) |
| `okf_tailscale_apply` | Applies the Tailscale serve/funnel configuration |
| `okf_tailscale_cert` | Requests the HTTPS certificate via `tailscale cert` |
| `okf_tailscale_reset` | Resets Tailscale funnel & serve |
| `okf_update_bundle_metadata` | Updates the root OKF bundle metadata while preserving extension fields |

## 9. OKF v0.3 page format

Every page the agent writes looks like this (you can edit it by hand too):

```markdown
---
type: Concept
title: MCP Architecture 2026
description: Technical specification of the SSE-based protocol
tags: [backend, mcp, security]
generated:
  by: cursor/cursor-dev
  at: "2026-12-07T12:00:00Z"
sources:
  - id: mcp-spec
    resource: https://modelcontextprotocol.io/specification/
    title: Model Context Protocol specification
status: stable
---

# MCP Architektur 2026

Here begins the free, human-readable Markdown body, with a claim attributed by its stable source ID.[^mcp-spec]

[^mcp-spec]: Model Context Protocol specification
```

Required field: `type`. Unknown types and extension keys are preserved. Relative paths resolve from the concept's directory; paths beginning with `/` resolve from the bundle root. Trust uses only verification events at or after `generated.at`. LLMWikiNG reports Attested Computation contract readiness but does not execute computations or attest runtime receipts. The MCP writer supplies generation timestamps automatically.

---



---

## 10. MCP Prompts (56 prompts)

The server currently registers 55 MCP prompts. A prompt is an agent instruction/template, not necessarily a one-to-one wrapper around a tool; whether a client displays prompts as slash commands depends on that client. Use MCP `prompts/list` to query the live catalog and `prompts/get` to retrieve a prompt.

| Prompt | Description |
|:---|:---|
| `/wikis` | Listet alle Wikis mit Metadaten auf. |
| `/wiki-create` | Erstellt ein neues Wiki. |
| `/wiki-update` | Bearbeitet Name, Beschreibung oder Slug eines Wikis. |
| `/wiki-okf-metadata` | Bearbeitet OKF-Bundle-Metadaten der Wurzel-index.md. |
| `/wiki-delete` | Loescht ein Wiki (ausser 'main'). |
| `/pages` | Listet alle Wiki-Seiten auf (optional gefiltert). |
| `/read` | Liest eine Wiki-Seite vollstaendig aus. |
| `/sources-audit` | Audits source coverage across wikis and adds only evidence-backed citations. |
| `/sources-review` | Reconciles claim/source mismatches using original evidence and records the outcome. |
| `/weekly-claim-spot-check` | Reviews this week's random source-backed page sample against archived originals. |
| `/write` | Erstellt oder aktualisiert eine Wiki-Seite. |
| `/page-delete` | Loescht eine Wiki-Seite. |
| `/export` | Exportiert eine Wiki-Seite nach output_docs/. |
| `/pending` | Listet ausstehende Rohquellen im raw/-Ordner auf. |
| `/ingest` | Processes pending source files and verifies each resulting wiki page. |
| `/ingest-text` | Ingests supplied text with summary, tags, timestamp, and verified source attribution. |
| `/ingest-file` | Ingests a local file and verifies its archived source citation. |
| `/ingest-url` | Imports a public webpage with original URL and archived snapshot citations. |
| `/search` | Volltextsuche im Wiki. |
| `/matrix-search` | Durchsucht den persistenten Matrix-Volltextindex. |
| `/context-pack` | Builds bounded, source-attributed context for an agent task. |
| `/matrix-ingest` | Indexiert ein Dokument direkt in den Matrix-Index. |
| `/stats` | Zeigt Wiki-Statistiken (Seiten, Woerter, Typen etc.). |
| `/graph` | Liefert Wissensgraph-Daten (Knoten und Kanten). |
| `/lint` | Gesundheitspruefung des Wikis (verwaiste Seiten, defekte Links etc.). |
| `/maintenance-audit` | Reads the latest scheduled all-wiki audit; follow signals with full lint and original-source review. |
| `/raw-list` | Listet alle Rohquellen-Dateien im raw/-Verzeichnis auf. |
| `/raw-read` | Liest den Inhalt einer Rohquellen-Datei. |
| `/status` | Zeigt Systemstatus (Version, Wikis, Nutzer, API-Keys). |
| `/sync` | Synchronizes the Matrix search index and generated wiki index/log for one or all wikis. |
| `/audit` | Zeigt Audit-Logs (mit Filter und Pagination). |
| `/cache` | Zeigt Cache-Statistiken. |
| `/cache-clear` | Leert den gesamten In-Memory-Cache. |

The daily maintenance worker runs lint serially for every wiki off the request loop and persists bounded summaries in `data/maintenance_audits.sqlite3`. Read its latest result with `okf_maintenance_audit_status()`. The report covers structure and recorded freshness signals; it does not prove or automatically detect all semantic contradictions. Compare claims with archived originals and leave uncertain conflicts open for human review.
| `/users` | Listet alle registrierten Benutzer auf. |
| `/user-create` | Erstellt einen neuen Systembenutzer. |
| `/user-edit` | Bearbeitet einen Systembenutzer (Name, Passwort, Rolle, Status). |
| `/user-delete` | Loescht einen Systembenutzer. |
| `/api-keys` | Listet alle API-Keys auf. |
| `/api-key-create` | Erstellt einen neuen API-Key. |
| `/api-key-delete` | Loescht einen API-Key anhand seiner ID. |
| `/mcp-keys` | Listet alle Per-User MCP-Keys auf. |
| `/mcp-key-create` | Erstellt einen neuen Per-User MCP-Key. |
| `/mcp-key-delete` | Loescht einen Per-User MCP-Key. |
| `/backups` | Listet alle verfuegbaren Server-Backups auf. |
| `/backup` | Erstellt ein neues Server-Backup. |
| `/restore` | Stellt ein Backup vom Server wieder her. |
| `/check-update` | Prueft ob auf GitHub ein Update verfuegbar ist. |
| `/update` | Fuehrt ein System-Update aus (update.sh). |
| `/update-lwk` | Fuehrt ein LLMWikiNG System-Update aus (update.sh). |
| `/updatelwk` | Fuehrt ein LLMWikiNG System-Update aus (update.sh). |
| `/tailscale-status` | Zeigt den Tailscale-Status und die Konfiguration. |
| `/tailscale-save` | Speichert die Tailscale-Konfiguration. |
| `/tailscale-setup` | Fuehrt das Tailscale One-Click-Setup aus. |
| `/tailscale-apply` | Wendet Tailscale serve/funnel an. |
| `/tailscale-cert` | Fordert das HTTPS-Zertifikat via tailscale cert an. |
| `/tailscale-reset` | Setzt Tailscale funnel & serve zurueck. |

---

## 11. Troubleshooting

*   **401 Unauthorized** — wrong `X-MCP-Key` or `X-API-Key`. Check `config.json` or regenerate the API key under *Settings → API Keys*.
*   **Connection refused** — check the host/port and that the server is up (`okf_system_status` via the REST API or the Web UI).
*   **Agent can't find the tools** — confirm the MCP block is saved in the correct config file for your client and restart the client.
*   **Ingest seems to do nothing** — run `okf_system_sync` afterwards; search index updates only on sync.

---

*This page is part of the LLMWikiNG source tree and is kept in the `main` wiki so it is always available to both humans and agents.*
