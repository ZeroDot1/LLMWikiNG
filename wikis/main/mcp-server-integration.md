---
type: Reference
title: "LLMWikiNG MCP Server — Integration & Tool Reference"
description: "Complete guide to embedding the LLMWikiNG MCP (Model Context Protocol) server into Antigravity agy, Claude Desktop, Cursor, OpenCode, and other agents, plus a per-tool reference with copy-paste prompts. Replace the example host/keys with your own."
tags: [mcp, okf, opencode, agy, integration, reference, ai-agent]
generated:
  by: llmwiking/documentation
  at: 2026-07-27T16:50:00Z
status: stable
---

# LLMWikiNG MCP Server — Integration & Tool Reference

This page explains exactly how to connect the LLMWikiNG **MCP (Model Context Protocol)** server to AI coding agents such as **Antigravity `agy`**, **Claude Desktop**, **Cursor**, **OpenCode**, and any other MCP-compatible client. It also documents **every one of the 47 MCP tools** with ready-to-use prompts you can paste into your agent so it reads from and writes to your wiki automatically.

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
8. [Full tool reference (47 tools)](#8-full-tool-reference-47-tools)
10. [MCP Prompts (46 Remote Slash Commands)](#10-mcp-prompts-46-remote-slash-commands)
9. [OKF v0.3 page format](#9-okf-v03-page-format)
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

Sobald die Konfiguration gespeichert ist, werden alle **47 MCP Tools** und **46 Remote Slash-Commands** automatisch in `agy` geladen:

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

Under the hood, the agent uses `okf_ingest_text` (for text/URL content) or writes a raw file and calls `okf_process_pending` (for batch ingestion). After ingesting, it runs `okf_system_sync` so the search index and embeddings are up to date.

### 7.3 Keep the wiki in sync
After any write or ingest, ask:
> "Sync the main wiki so the index and embeddings are refreshed."

→ `okf_system_sync({ wiki: "main" })`.

---

## 8. Full tool reference (47 tools)

Each entry shows the tool, what it does, and a **copy-paste prompt** you can give your agent.

### Wikis
*   **`okf_list_wikis`** — List all wikis with metadata.
    > "List all wikis."
*   **`okf_create_wiki`** — Create a new wiki (slug auto-generated).
    > "Create a wiki called 'Project Phoenix'."
*   **`okf_update_wiki`** — Rename / re-describe / re-slug a wiki.
    > "Rename the wiki 'phoenix' to 'Project Phoenix'."
*   **`okf_delete_wiki`** — Delete a wiki (never `main`).
    > "Delete the wiki 'old-draft'."

### Pages
*   **`okf_list_pages`** — List pages in a wiki (with type info).
    > "List all pages in the main wiki."
*   **`okf_read_concept`** — Read a page (frontmatter + Markdown body).
    > "Read the page 'python' from the main wiki."
*   **`okf_write_concept`** — Create or update a page in OKF format.
    > "Create a Reference page 'API Design' in main with tags [api, design] and this content: <text>."
*   **`okf_delete_page`** — Delete a page (system pages protected).
    > "Delete the page 'draft-notes' from main."
*   **`okf_export_page`** — Export a page to `output_docs/`.
    > "Export the page 'python' to a file."

### Ingestion & Raw sources
*   **`okf_list_pending`** — List raw sources waiting for ingest.
    > "What raw files are waiting to be ingested?"
*   **`okf_process_pending`** — Ingest all pending raw sources.
    > "Process all pending raw sources in the main wiki."
*   **`okf_ingest_text`** — Ingest raw text/URL into a wiki.
    > "Ingest this text into main as a Concept titled 'Daily Log': <text>."
    > "Ingest the URL https://example.com/article into main as a Reference."
*   **`okf_read_raw`** — Read a raw source file from `raw/`.
    > "Show me the raw file 'spec.txt'."
*   **`okf_list_raw`** — List all raw source files.
    > "List the raw sources."

### Search & Knowledge
*   **`okf_search`** — Full-text + semantic search across pages.
    > "Search the main wiki for 'deployment pipeline'."
*   **`okf_wiki_stats`** — Wiki statistics (pages, words, types).
    > "Show stats for the main wiki."
*   **`okf_graph`** — Knowledge graph (nodes + edges / links).
    > "Show the knowledge graph of the main wiki."
*   **`okf_lint`** — Wiki health check (orphans, missing links, stale).
    > "Run a lint/health check on the main wiki."

### System
*   **`okf_system_status`** — System status (version, users, wikis).
    > "What's the system status?"
*   **`okf_system_sync`** — Synchronize a wiki (index + embeddings).
    > "Sync the main wiki."
*   **`okf_audit_logs`** — Show audit logs (optionally filtered by action).
    > "Show the audit logs."
*   **`okf_cache_stats`** — Cache statistics.
    > "Show cache stats."
*   **`okf_cache_clear`** — Clear the cache.
    > "Clear the cache."

### Users & API Keys
*   **`okf_list_users`** — List users.
    > "List all users."
*   **`okf_create_user`** — Create a user.
    > "Create a user 'ci-bot' with role 'user'."
*   **`okf_update_user`** — Edit a user (name, password, role, active status). Blocks self-deactivation, self role-demotion, and removal of the last admin.
    > "Rename the user 'ci-bot' to 'cicd-bot' and set role to 'viewer'."
*   **`okf_delete_user`** — Delete a user.
    > "Delete the user 'ci-bot'."
*   **`okf_list_api_keys`** — List API keys (no secrets shown).
    > "List API keys."
*   **`okf_create_api_key`** — Create an API key.
    > "Create an API key for user 'ci-bot' named 'ci-key'."
*   **`okf_delete_api_key`** — Delete an API key.
    > "Delete the API key 'ci-key'."
*   **`okf_list_mcp_keys`** — List per-user MCP keys with tool permissions.
    > "List all MCP keys."
*   **`okf_create_mcp_key`** — Create a per-user MCP key with allowed tool groups.
    > "Create an MCP key 'agent-key' with tool permissions."
*   **`okf_delete_mcp_key`** — Revoke an MCP key.
    > "Delete the MCP key 'agent-key'."

### Backups
*   **`okf_list_backups`** — List stored `.tar.xz` server backups.
    > "List all server backups."
*   **`okf_create_backup`** — Create a full `.tar.xz` system backup tarball.
    > "Create a server backup."
*   **`okf_restore_backup`** — Restore a server backup.
    > "Restore the backup 'backup_2026.tar.xz'."

### Updates
*   **`okf_check_update`** — Check GitHub for a newer version (Slash-Command: `/check-update`).
    > "Is there an update available?"
*   **`okf_run_update`** — Run the Git-based system update (Slash-Command: `/update`, `/update-lwk` or `/updatelwk`).
    > "Run the system update."
*   **`okf_run_update_stream`** — Run update with live progress stream output.
    > "Run the system update with live streaming logs."

### Tailscale & Funnel
*   **`okf_tailscale_status`** — Show Tailscale status & configuration (serve/funnel URLs, cert state).
    > "What is the current Tailscale status?"
*   **`okf_tailscale_save`** — Save the Tailscale configuration (hostname, auth key, ports, funnel/serve flags).
    > "Save the Tailscale config with hostname 'llmwiking' and funnel enabled."
*   **`okf_tailscale_setup`** — Run the One-Click setup (Tailscale up + serve/funnel + certificate).
    > "Run the full Tailscale setup with my auth key."
*   **`okf_tailscale_apply`** — Apply the serve/funnel configuration.
    > "Apply the Tailscale serve and funnel config."
*   **`okf_tailscale_cert`** — Request the HTTPS certificate via `tailscale cert`.
    > "Fetch the Tailscale HTTPS certificate."
*   **`okf_tailscale_reset`** — Reset Tailscale funnel & serve.
    > "Reset Tailscale funnel and serve."

---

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

## 10. MCP Prompts (46 Remote Slash Commands)

Every MCP tool has a corresponding **MCP Prompt (Slash Command)** registered on the server. When connected to LLMWikiNG via MCP, type `/` in your client chat (AGY, OpenCode, Cursor, Claude Code) to invoke commands directly:

| Slash Command | Arguments | Underlying Tool |
|:---|:---|:---|
| `/wikis` | — | `okf_list_wikis` |
| `/wiki-create` | `<name> [slug] [description]` | `okf_create_wiki` |
| `/wiki-update` | `<wiki> [name] [description] [new_slug]` | `okf_update_wiki` |
| `/wiki-delete` | `<wiki>` | `okf_delete_wiki` |
| `/pages` | `[wiki] [type_filter]` | `okf_list_pages` |
| `/read` | `<slug> [wiki]` | `okf_read_concept` |
| `/write` | `<slug> <title> <content> [wiki]` | `okf_write_concept` |
| `/page-delete` | `<slug> [wiki]` | `okf_delete_page` |
| `/export` | `<slug> [wiki]` | `okf_export_page` |
| `/pending` | `[wiki]` | `okf_list_pending` |
| `/ingest` | `[wiki]` | `okf_process_pending` |
| `/ingest-text` | `<text> [wiki] [title]` | `okf_ingest_text` |
| `/search` | `<query> [wiki]` | `okf_search` |
| `/stats` | `[wiki]` | `okf_wiki_stats` |
| `/graph` | `[wiki]` | `okf_graph` |
| `/lint` | `[wiki]` | `okf_lint` |
| `/raw-list` | — | `okf_list_raw` |
| `/raw-read` | `<filename>` | `okf_read_raw` |
| `/status` | — | `okf_system_status` |
| `/sync` | `[wiki]` | `okf_system_sync` |
| `/audit` | `[limit] [action] [username]` | `okf_audit_logs` |
| `/cache` | — | `okf_cache_stats` |
| `/cache-clear` | — | `okf_cache_clear` |
| `/users` | — | `okf_list_users` |
| `/user-create` | `<username> <password> [role]` | `okf_create_user` |
| `/user-edit` | `<username> [new_username] [password] [role] [active]` | `okf_update_user` |
| `/user-delete` | `<username>` | `okf_delete_user` |
| `/api-keys` | — | `okf_list_api_keys` |
| `/api-key-create` | `<name>` | `okf_create_api_key` |
| `/api-key-delete` | `<key_id>` | `okf_delete_api_key` |
| `/mcp-keys` | — | `okf_list_mcp_keys` |
| `/mcp-key-create` | `<name> [allowed_tools]` | `okf_create_mcp_key` |
| `/mcp-key-delete` | `<key_id>` | `okf_delete_mcp_key` |
| `/backups` | — | `okf_list_backups` |
| `/backup` | — | `okf_create_backup` |
| `/restore` | `<filename>` | `okf_restore_backup` |
| `/check-update` | — | `okf_check_update` |
| `/update` | — | `okf_run_update` |
| `/tailscale-status` | — | `okf_tailscale_status` |
| `/tailscale-save` | `[hostname] [proxy_target] [auth_key]` | `okf_tailscale_save` |
| `/tailscale-setup` | `<auth_key> [hostname] [funnel]` | `okf_tailscale_setup` |
| `/tailscale-apply` | — | `okf_tailscale_apply` |
| `/tailscale-cert` | — | `okf_tailscale_cert` |
| `/tailscale-reset` | — | `okf_tailscale_reset` |

---

## 11. Troubleshooting

*   **401 Unauthorized** — wrong `X-MCP-Key` or `X-API-Key`. Check `config.json` or regenerate the API key under *Settings → API Keys*.
*   **Connection refused** — check the host/port and that the server is up (`okf_system_status` via the REST API or the Web UI).
*   **Agent can't find the tools** — confirm the MCP block is saved in the correct config file for your client and restart the client.
*   **Ingest seems to do nothing** — run `okf_system_sync` afterwards; search index updates only on sync.

---

*This page is part of the LLMWikiNG source tree and is kept in the `main` wiki so it is always available to both humans and agents.*
