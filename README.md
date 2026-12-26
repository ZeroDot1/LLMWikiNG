

# LLMWikiNG (OKF Edition)

**Current release: 3.3.2.3** | [WEB] **[Project Website (GitHub Pages)](https://zerodot1.github.io/LLMWikiNG/)** |  **[Sponsor / Donate](https://shorturl.at/ctzKO)**

> **v3.3.2.3 Highlights:** Native `async def` MCP tools (`okf_system_status`, `okf_system_sync`, `okf_create_wiki`, `okf_delete_wiki`), `minimal_core` (`minimal-core`) 8-tool MCP preset for local LLMs, adaptive multi-core scaling (up to 24 workers via `run_bounded_parallel()`), WCAG screenreader/keyboard landmarks (`skip-link`, `aria-live`, `Escape` menu close), CSP-safe hover/focus/touch/idle prefetching, zero-external-fonts (`font-src 'self'`), ES2026 `AbortSignal.timeout`/`scheduler.yield`, OpenGraph/Twitter social previews, bilingual Support & Contribute section (`#support`) with full DE/EN parity, and project website links across UI, CLI, and MCP.

LLMWikiNG is a self-hosted knowledge management application for teams and administrators in organizations, universities, and research environments. It stores wiki pages as readable Markdown, archives ingested source documents, and provides a Web UI, REST API, and MCP interface for people and AI agents.

New concepts written through supported application interfaces use the Open Knowledge Format (OKF) v0.3 metadata model. Search and synchronization use the Matrix index. See the sections below for installation, configuration, source handling, access control, and operational interfaces.

**Author:** ZeroDot1

*A big thank you to [tevsa](https://github.com/tevsa) for the great idea and support!*

---

### Support and maintenance
Report defects and operational issues through the project's GitHub issue tracker. Review the AGPL-3.0 license and your organization's security, backup, and data-retention requirements before deployment.

---

Ingested material is converted into structured wiki pages that can be read and edited without a proprietary client. Source metadata and a distinct Sources section keep references attached to the resulting pages. Agents can update related pages when the source supports those changes; administrators retain control over the stored files and integrations.

---

##  Architecture

The project is built on three layers:

1. **Raw sources (`raw/<wiki>/`)**: Archived original documents (articles, PDFs, notes) used as source material. Retention and deletion are controlled by the operator.
2. **The Wikis (`wikis/<slug>/`)**: Collections of interlinked Markdown concepts, each with a bundle index (`index.md`) and chronological log (`log.md`). Existing installations using `wiki/` are migrated to `wikis/main/` on startup.
3. **The CLI & configuration**: `wiki.sh` manages local wiki operations. Application settings are stored in `config.json`; agent instructions and examples are also provided in `.agy.yaml` and the MCP integration guide.

---

##  Features & Commands (`wiki.sh`)

The CLI script `wiki.sh` bundles all operations for managing the wiki:

*   `./wiki.sh init` – Initializes the folder structure, creates `index.md` and `log.md`, and builds the Matrix search index.
*   `./wiki.sh ingest <source-file>` – Reads and archives a source, creates/updates a wiki page with a model-generated summary when available or a deterministic extractive summary otherwise, adds tags and source references, and updates the index and log.
*   `./wiki.sh search "<search-term>"` – Performs a token-saving Matrix full-text search (FTS5, JSON output for agents).
*   `./wiki.sh lint` – Runs a health check (finds orphaned pages, missing links, incomplete pages).
*   `./wiki.sh sync` – Synchronizes the selected wiki with the persistent Matrix search index.
*   `./wiki.sh export <page>` – Exports a page for sharing to `output_docs/`.
*   `./wiki.sh list` – Lists all current wiki pages.
*   `./wiki.sh status` – Shows statistics about the wiki, raw sources, and the LLM backend.
*   `./wiki.sh config` – Shows the current configuration.
*   `./wiki.sh update` – Runs the same dependency-aware self-update as `./update.sh`.
*   `./wiki.sh reset [--yes]` – Resets the selected wiki and clears raw sources, exports, and the Matrix index. Use `--yes` for non-interactive execution.
*   `./wiki.sh reindex` – Regenerates the wiki's `index.md` after manual changes. Use `matrix-rebuild` to rebuild the persistent search index.
*   `./wiki.sh --wiki <slug>` – Run any command against a specific wiki slug.
*   `./wiki.sh help` – Shows the help page with all commands.
*   `./wiki.sh --version` – Outputs the current version number.

---

## [WEB] Web Interface (`run.py` / FastAPI)

In addition to the CLI, the project provides a browser interface for administration and wiki use:

*   ** Dashboard & Navigation**: Overview of all current wiki pages, statistics, and system state.
*   **[WRITE] Universal Editor (WYSIWYG & Markdown)**: Integrated dual-mode editor for creating and editing wiki pages under `wikis/<slug>/` and raw sources under `raw/` directly in the browser — with WYSIWYG formatting (bold, italic, lists, quotes, code, links, images) and raw Markdown source mode including YAML frontmatter.
*   **[GRAPH] Interactive Knowledge Graph**: Visualizes page relationships in a 2D network using the project's Canvas renderer. It supports paginated loading, node search, tag filtering, a detail panel with direct page links, graph statistics, zoom controls, fullscreen mode, and a wiki switcher. Graph relationships are structural signals; the graph does not independently verify factual contradictions.
*   **[NEWS] Weekly Reports & Email Briefings**: Aggregate weekly changes, generate new briefing files in the wiki, and send them securely via the integrated SMTP client to your recipients. Configuration is done via the web interface (saved in `config.json`) with integrated quick presets for **Gmail**, **ProtonMail Bridge**, and **Mail.ru**.
*   **⏳ Pending Ingest**: Shows un-ingested files in `raw/` and allows ingesting them individually or as a batch ("Ingest All") via the web interface.
*   **[IN] Network & Web Ingest**:
    - **Web Interface**: Upload files, import public web pages, paste text, or bookmark a URL in `ingestlater.md`.
    - **REST API and MCP**: Submit text, supported files, or public web URLs for processing. Ingestion archives the original and writes source metadata plus a final Sources section; summaries use the configured language model or a deterministic extractive fallback.
*   **[OUT] Export Management**: View all exported documents in the browser, read them rendered, or download them directly.
*   **[TAG] Tag Cloud & Wikipedia-Style Tags**: Each wiki page displays its tags in a clean, Wikipedia-style category/tags box at the bottom of the article. All tags and inline `#hashtags` in body content are clickable links leading to the **Tag Cloud** page (`/tags`). Tags are automatically generated during ingest and sync if missing, and centrally persisted in `data/tags.json`. The search page supports **`tag:name`** and **`#name`** syntax with score boosting.
*   **[SEARCH] Search with Term Highlighting & Tag Syntax**: Full-text search with BM25 ranking and **Cross-Wiki-Search** (`wiki=all`). Supports **`tag:name`** and **`#name`** inline syntax with tag pills rendered on search results. Tag autocomplete appears when typing `tag:`. Results show term highlights and wiki labels and support arrow-key navigation.
*   **⬇ Self-Update**: Integrated update function — checks for a newer GitHub version and updates with one click. Before replacing code, it backs up user state (data, wikis, raw sources, exports, configuration, and selected working files) under `/tmp`, installs the target version dependencies, and restores the backed-up state.
*   **[CFG] Settings & Keys Management**: Central configuration page with tabs for language selection, **Appearance (Dark/Light)**, **AI-Integration** (Ollama Endpoint configuration and dynamic AI tool paths `opencode`, `hermes`, `agy`), **Wiki Management** (create, edit, delete wikis with responsive table view showing page count, file count, total size, and last modified date per wiki), **User Management** (create, edit, delete users; change name, password, role, active status with self/last-admin lockout protection), **API-Key & Per-User MCP-Key Management** (with interactive permission editing for tool groups, allowed tools, active status, user assignments, and secure password-based recovery), ** Tailscale & Funnel Integration** (same-container One-Click Tailscale setup, Tailnet private access via `serve`, public HTTPS ingress via `funnel`, and automated/manual SSL/TLS certificate fetching via `tailscale cert` for remote MCP/API access by Claude, Grok, Cursor, or AGY), **Server-Side Backups** (create `.tar.xz` server backups, restore, download, delete), **Interactive MCP Client Configurator** (build customized config snippets for Antigravity `agy`/IDE, OpenCode, and Hermes Agent), SMTP email configuration, health check, and update function.
*   **[SEC] Audit Logging & Data Export**: SQLite-based, per-category toggleable logging system recording all security actions (search, ingest, logins, API-keys, MCP-keys, Tailscale operations, backups, pages, wikis). Captures timestamps, usernames, IPs. Admins can search, filter by category/action, and export logs to **JSON** or **CSV**. Replaces logbuch entirely.
*   **[SYNC] Background File Watcher**: Optional watchdog-based file watcher (`enable_watcher` in configuration) that monitors wiki directories for `.md` changes and triggers incremental sync automatically. It is an application setting, not a `wiki.sh watcher` CLI command.
*   ** Page Version History**: Date-based versioning without Git. Supported page update paths save snapshots, retaining up to 30 versions per page. The history endpoints are `/wiki/<name>/<page>/history` and `/wiki/<name>/<page>/history/<version-id>`; the CLI does not provide a `history` command.
*   ** Appearance**: The theme (Dark/Light) is changed exclusively in the settings (`/settings?tab=theme`) and persisted in `config.json`. Dark mode is the default and is loaded server-side — without a toggle in the sidebar.

### Progressive Web App (PWA)

The Web UI exposes a web manifest, install controls, and a versioned service worker under the configured base path. In secure browser contexts, the service worker caches the generic offline page and selected static assets, then removes its older versioned cache after activation. It does **not** cache authenticated pages, wiki content, API responses, search results, or MCP traffic. When offline, page navigation shows a generic offline screen; wiki browsing and editing still require a live server connection. Browsers without service-worker support can continue using the regular website.

### Starting the Web Interface:
The web server runs on Uvicorn, an ASGI server.

Start the server simply via the starter script:
```bash
./start.sh
```
*   *Development mode with live reload:* `./start.sh -d`
*   *Specific port:* `./start.sh 9090`
*   *Set start language:* `./start.sh --lang en`

Then open `http://localhost:8080/LLMWikiNG/` (or the port and base path printed/configured for your instance) in your browser.

### Server Parameters

The web server (`run.py`, FastAPI/uvicorn) can be started directly or via `start.sh` with the following parameters:

| Parameter | Via start.sh | Description |
|-----------|--------------|-------------|
| `--port, -p PORT` | `./start.sh 9090` | Port (default: 8080). `start.sh` automatically searches for the next free port. |
| `--host, -H HOST` | — (always `0.0.0.0`) | Bind address (default: `0.0.0.0`) |
| `--debug, -d` | `./start.sh -d` | Debug mode (Uvicorn with live reload) |
| `--lang, -l CODE` | `./start.sh --lang en` | Start language (e.g. `de`, `en`). Overrides the value from `config.json`. |
| `--reset` | `./start.sh --reset` | **Reset server:** Irreversibly deletes all wiki pages, raw sources, and exports. Resets the wiki to factory state. |
| `--reset -y` | `./start.sh --reset -y` | Perform reset non-interactively (without prompt). |

All parameters can also be passed to the launcher, which selects and verifies the free-threaded runtime:
```bash
./start.sh --port 9090 --lang en -d
```

Each authenticated user has an independent language preference stored in the user profile. The global `config.json` language remains only the fallback for anonymous requests and startup:
```json
{
  "language": "de"
}
```
If no `--lang` parameter is passed, the server uses the value from `config.json`. If that is also missing, German (`de`) is used as a fallback.

### [WEB] Common Web UI Routes

The main browser routes below are under the configurable base path **`/LLMWikiNG`**
(bypassable via `LLMWIKI_BASE_PATH`, e.g. for `example.com/LLMWikiNG/wiki/<Name>/`).
Multiple **wikis** are managed under `wikis/<name>/`; the original `wiki/`
is automatically moved to `wikis/main/` on first start.

*   `/` – Dashboard: Overview of all wikis + activity.
*   `/login`, `/logout` – Login (username + password, signed cookie).
*   `/register` – User registration (called on first start for setup).
*   `/users`, `/users/<id>/edit`, `/users/<id>/delete` – User management (admin only).
*   `/api-keys`, `/api-keys/<id>/delete` – API-key management (admin only).
*   `/api-keys/reveal` – **API-Key Recovery**: After password entry, securely decrypts and displays existing keys in the web interface.
*   `/wikis/new` – Create a new wiki via the web UI.
*   `/wiki/<name>/` – Wiki home page (`index.md` of the wiki).
*   `/wiki/<name>/<page>` – Rendered Markdown view of a wiki page with backlinks/trail.
*   `/wiki/<name>/<page>/export` – Copies the page to `output_docs/`.
*   `/wiki/<name>/<page>/history` – Lists saved page versions.
*   `/wiki/<name>/<page>/delete` – Deletes the page.
*   `/raw`, `/raw/<filename>` – Raw source management.
*   `/pending`, `/pending/ingest/<filename>`, `/pending/ingest-all` – Pending ingest.
*   `/export`, `/export/<filename>` – Export management.
*   `/graph` – Interactive knowledge graph (custom Canvas engine, no external libs).
*   `/graph/data?wiki=<name>` – Complete graph data as JSON (cached in-memory).
*   `/graph/data/paginated?wiki=<name>&page=0&page_size=200&tag=` – Paginated graph data for lazy loading in larger wikis.
*   `/ingest` (GET/POST) – Ingest center (upload, URL notes, batch).
*   `/search?q=` – BM25 full-text search with match highlighting.
*   `/lang/<code>` – Language switch (cookie).
*   `/about` – About page.
*   `/admin/status`, `/admin/sync`, `/admin/update`, `/admin/clear-log` – Admin tools (sync now with persistent per-wiki SyncStatus JSON).
*   `/api/v1/system/health` – System health endpoint with readiness, source freshness, SyncStatus, and local aggregate usage data.
*   `/api/v1/wikis/{wiki}/usage` – Local aggregate page-read statistics without storing queries or page contents.
*   `/status`, `/lint`, `/config`, `/settings`, `/briefings` – Statistics, linter, SMTP, settings, weekly reports.
*   `/edit`, `/edit/preview`, `/edit/save` – [WRITE] Universal editor (WYSIWYG & Markdown).

### [AUTH] Authentication & API

The web interface is **password-protected** (Argon2 hashes, signed sessions).
On **first start** (when the user database is empty), every request is automatically redirected to `/register` to create the first user as administrator.
Upon registration, a **default API key** is automatically generated for the user. Although warned that keys are only displayed once, administrators can securely decrypt and view their API keys again at any time under **Settings** -> **API-Keys** by verifying their password.
After initial setup, self-registration is automatically disabled to protect the system. The administrator can re-enable or disable registration at any time in the **Settings** (`/settings` -> checkbox "Allow registration of new users"). Additional users and API keys can be managed directly in the administration.

Many wiki and administrative operations are also available through the **JSON API** under `/LLMWikiNG/api/v1`,
protected by **API keys** (`X-API-Key` header) or **session cookies** (automatic
fallback for the web browser). A key can optionally
require that an additional password (`X-API-Password`) is sent:

#### Direct Network Ingest via curl:
To ingest a document remotely into the `main` wiki and process it into a source-attributed page:
```bash
# Upload a Markdown file without requiring a password:
curl -X POST \
  -H "X-API-Key: llmw_dein_api_key_hier" \
  -F "file=@/path/to/document.md" \
  "http://<server-host>:<host-port>/LLMWikiNG/wiki/main/api/ingest"
```

| Method | Path | Protection |
|---------|------|--------|
| `GET`  | `/api/v1/wikis` | API key |
| `POST` | `/api/v1/wikis` | API key (admin) |
| `PUT`  | `/api/v1/wikis/<slug>` | API key (admin) |
| `PATCH` | `/api/v1/wikis/<slug>/okf-metadata` | API key (admin; update root OKF `okf_version`, `title`, `description`, or `license`; unknown extension fields and index body are retained) |
| `DELETE` | `/api/v1/wikis/<slug>` | API key (admin) |
| `GET`  | `/api/v1/wikis/<wiki>/pages` | API key |
| `GET`  | `/api/v1/wikis/<wiki>/pages/<slug>` | API key |
| `GET` | `/api/v1/wikis/<wiki>/page/<slug>` | API key (legacy singular page route) |
| `GET` | `/api/v1/wikis/<wiki>/stats` | API key (wiki-specific statistics) |
| `POST` | `/api/v1/wikis/<wiki>/context-pack` | API key; JSON `{ "query": "...", "max_tokens": 4000, "hops": 1, "limit": 8 }` |
| `GET`  | `/api/v1/sources/missing?wiki=all&limit=100&offset=0` | API key (find missing source metadata/footer; set `include_complete=true` to audit every page and get coverage counts) |
| `GET` | `/api/v1/sources/spot-checks/current` | API key (read this week's random source-backed sample) |
| `GET` | `/api/v1/maintenance/audit?wiki=<slug>` | API key (latest scheduled all-wiki structural/source-freshness audit; omit `wiki` for all) |
| `POST` | `/api/v1/sources/spot-checks/<item_id>/result` | API key (record a sample review) |
| `PATCH` | `/api/v1/wikis/<wiki>/pages/<slug>/sources` | API key (+ scope `write`, update multiple page sources) |
| `GET` | `/api/v1/sources/reviews?wiki=all&status=needs_human_review&limit=100&offset=0` | API key (list claim/source discrepancy reports) |
| `POST` | `/api/v1/wikis/<wiki>/pages/<slug>/source-reviews` | API key (flag an exact claim, reason, and affected source IDs) |
| `PATCH` | `/api/v1/wikis/<wiki>/pages/<slug>/source-reviews/<review-id>` | API key (record an evidence-linked resolution after page content or source metadata changed) |
| `POST` | `/api/v1/wikis/<wiki>/pages` | API key (+ scope `write`) |
| `POST` | `/api/v1/wikis/<wiki>/pages/<slug>/export` | API key |
| `POST` | `/api/v1/wikis/<wiki>/ingest` | API key (file upload to pending sources) |
| `GET`  | `/api/v1/wikis/<wiki>/pending` | API key |
| `POST` | `/api/v1/wikis/<wiki>/ingest/process` | API key |
| `GET`  | `/api/v1/wikis/<wiki>/graph` | API key |
| `GET` | `/api/v1/wikis/<wiki>/graph/multi` | API key (multi-edge graph data) |
| `GET` | `/api/v1/wikis/<wiki>/graph/tda` | API key (topological graph analysis) |
| `GET` | `/api/v1/wikis/<wiki>/graph/magma` | API key (MAGMA graph/retrieval data) |
| `GET` | `/api/v1/wikis/<wiki>/graph/paginated` | API key (bounded graph pagination) |
| `GET`  | `/api/v1/search?q=&wiki=` | API key |
| `GET`  | `/api/v1/stats?wiki=` | API key |
| `GET`  | `/api/v1/wikis/<wiki>/lint` | API key |
| `GET` | `/api/v1/wikis/<wiki>/tags` | API key |
| `GET` | `/api/v1/wikis/<wiki>/search?q=` | API key (wiki-scoped search) |
| `POST` | `/api/v1/wikis/<wiki>/sync` | API key (synchronize one wiki) |
| `GET` | `/api/v1/wikis/<wiki>/usage` | API key (aggregate page-read counts) |
| `GET` | `/api/v1/mcp/stats` | API key (MCP usage statistics) |
| `GET` | `/api/v1/cache/stats` | API key |
| `POST` | `/api/v1/cache/clear` | API key (admin) |
| `GET`  | `/api/v1/status` | API key |
| `GET`  | `/api/v1/system/status` | API key (admin) |
| `POST` | `/api/v1/system/sync` | API key (admin) |
| `GET`  | `/api/v1/system/audit` | API key (admin) |
| `GET`  | `/audit/export?fmt=json\|csv` | Session / API key (admin log export) |
| `GET`  | `/api/v1/system/backups` | API key (admin) |
| `POST` | `/api/v1/system/backups` | API key (admin backup create) |
| `POST` | `/api/v1/system/backups/<filename>/restore` | API key (admin backup restore) |
| `DELETE` | `/api/v1/system/backups/<filename>` | API key (admin backup delete) |
| `GET`  | `/api/v1/system/update/check` | API key (admin) |
| `POST` | `/api/v1/system/update/run` | API key (admin) |
| `GET`  | `/api/v1/users` | API key (admin) |
| `POST` | `/api/v1/users` | API key (admin) |
| `DELETE` | `/api/v1/users/<id>` | API key (admin) |
| `GET`  | `/api/v1/api-keys` | API key (admin) |
| `POST` | `/api/v1/api-keys` | API key (admin) |
| `DELETE` | `/api/v1/api-keys/<id>` | API key (admin) |
| `GET`  | `/api/v1/mcp-keys` | API key (admin) |
| `GET` | `/api/v1/mcp-keys/tool-groups` | API key (admin; available MCP permission groups) |
| `POST` | `/api/v1/mcp-keys` | API key (admin create per-user MCP key) |
| `PUT`  | `/api/v1/mcp-keys/<id>` | API key (admin edit per-user MCP key) |
| `DELETE` | `/api/v1/mcp-keys/<id>` | API key (admin revoke per-user MCP key) |
| `DELETE` | `/api/v1/raw/<filename>` | API key (admin; delete a raw source) |
| `POST` | `/api/v1/raw/delete` | API key (admin; delete raw sources) |
| `GET` | `/api/v1/raw` | API key (list archived raw sources) |
| `GET` | `/api/v1/export` | API key (export wiki content) |
| `GET` | `/api/v1/system/health` | API key (readiness, source freshness and sync health) |
| `POST` | `/api/v1/system/restart` | API key (admin) |
| `GET` | `/api/v1/system/users` | API key (admin; system user listing) |
| `GET` | `/api/v1/system/api-keys` | API key (admin; system key listing) |
| `GET` | `/api/v1/system/tailscale` | API key (admin; read configuration) |
| `POST` | `/api/v1/system/tailscale` | API key (admin; save configuration) |
| `GET` | `/api/v1/system/tailscale/status` | API key (admin) |
| `POST` | `/api/v1/system/tailscale/setup` | API key (admin) |
| `POST` | `/api/v1/system/tailscale/up` | API key (admin) |
| `POST` | `/api/v1/system/tailscale/down` | API key (admin) |
| `POST` | `/api/v1/system/tailscale/apply` | API key (admin) |
| `POST` | `/api/v1/system/tailscale/cert` | API key (admin) |
| `POST` | `/api/v1/system/tailscale/reset` | API key (admin) |
| `POST` | `/api/v1/system/tailscale/restart` | API key (admin) |
| `POST` | `/api/v1/system/tailscale/reveal` | API key (admin) |
| `POST` | `/wiki/<wiki>/api/ingest` | API key (direct file, text, or webpage URL ingest for a specific wiki) |
| `POST` | `/wiki/<wiki>/api/sync` | API key (direct sync for a specific wiki) |
| `GET`  | `/mcp/sse` | MCP API key (SSE channel for AI agents) |
| `POST` | `/mcp/messages` | MCP API key (JSON-RPC SSE message channel) |
| `POST` | `/mcp` | MCP API key (Streamable HTTP JSON-RPC channel) |

Example:
```bash
curl -H "X-API-Key: llmw_xxx" http://localhost:8080/LLMWikiNG/api/v1/wikis
```

### [WRITE] Integrated Editor
The web server has an integrated, split editor:
*   **WYSIWYG mode**: Enables comfortable writing with direct visual formatting (bold, italic, lists, quotes, horizontal rules, links, images, inline code) completely without external JS libraries (pure HTML5 ContentEditable).
*   **Markdown mode**: Offers the ability to edit the Markdown source including YAML frontmatter directly.
*   **Folder switch**: The editor loads and saves active wiki pages under `wikis/<slug>/` and raw drafts under `raw/`, based on the selected mode.

###  Appearance (Theme)

The appearance (Dark/Light) is controlled **exclusively in the settings** and
persisted in `config.json` (`"theme": "dark"` or `"light"`). Dark mode
is the default and is loaded server-side from `config.json` — there is deliberately
**no** toggle button in the sidebar or header (no flash/FOUC).

*   **Change theme:** `Settings → Appearance` (tab `theme`) → choose Dark/Light.
*   **Directly via API:** `POST /LLMWikiNG/theme/set` (form field `value=dark|light`, login required).
*   **Restore default:** Set the `"theme"` entry in `config.json` to `dark`.

---

##  Tailscale & Funnel Integration

LLMWikiNG includes a same-container **Tailscale** daemon integration for One-Click setup of private VPN connections (**Tailscale Serve**) and public HTTPS access (**Tailscale Funnel**). This allows remote AI agents (Claude, Grok, Cursor, AGY) and mobile users to access LLMWikiNG & MCP endpoints from anywhere without port forwarding, NGINX, or CGNAT issues.

###  Key Capabilities
- **Same-Container Architecture:** Runs `tailscaled` daemon directly inside the LLMWikiNG Docker container (no sidecar container required).
- **One-Click Setup:** Go to **Settings -> Tailscale**, enter your Auth-Key (`tskey-auth-...`), set your preferred hostname (default: `zerodot1sllmwiking`), check *Funnel*, and click **"Setup Everything"**.
- **Tailnet Serve (Private):** Securely proxies HTTPS traffic within your private Tailnet to local port `8080`.
- **Tailscale Funnel (Public):** Exposes your LLMWikiNG instance to the public internet under `https://<hostname>.<tailnet>.ts.net` with valid Tailscale HTTPS certificates. Access control remains enforced via session login, API Keys, and per-user MCP Keys.
- **Encrypted Storage & Security:** Auth keys are encrypted with system secrets in `data/tailscale.json` (chmod 0o600). Key reveal requires admin password authentication.
- **Audit Logging:** Every Tailscale operation (`tailscale_setup`, `tailscale_save`, `tailscale_up`, `tailscale_down`, `tailscale_apply`, `tailscale_reset`, `tailscale_reveal`) is logged under the `tailscale` category.

###  Docker & Docker Compose Setup
Ensure your `docker-compose.yml` mounts `/dev/net/tun` and grants networking capabilities:

```yaml
services:
  llmwiking:
    build: .
    container_name: llmwiking_app
    hostname: zerodot1sllmwiking
    ports:
      - "8082:8080"
    environment:
      - PORT=8080
      - HOST=0.0.0.0
      - TS_STATE_DIR=/var/lib/tailscale
      - TS_SERVE_CONFIG=/config/tailscale/serve.json
      - TS_HOSTNAME=zerodot1sllmwiking
    volumes:
      - ./data:/app/data
      - ./wikis:/app/wikis
      - ./ts-data:/var/lib/tailscale
      - ./ts-config:/config/tailscale
      - /dev/net/tun:/dev/net/tun
    cap_add:
      - NET_ADMIN
      - NET_RAW
    devices:
      - /dev/net/tun:/dev/net/tun
```

###  Remote Agent Access Snippet (Claude / Cursor / AGY)
Once Funnel is active, configure your AI agent with your public Tailscale URL:

```json
{
  "mcpServers": {
    "llmwiking": {
      "url": "https://zerodot1sllmwiking.<your-tailnet>.ts.net/LLMWikiNG/mcp/http",
      "headers": {
        "X-MCP-Key": "mcp_...",
        "X-API-Key": "llmw_..."
      }
    }
  }
}
```

---

##  Model Context Protocol (MCP) & Open Knowledge Format (OKF)

LLMWikiNG reads and writes OKF v0.3 concepts through the Web UI, REST API, MCP, search, lint, synchronization, graph, and exports. The shared consumer handles YAML 1.2 core values, current verification events, lifecycle and freshness, nested and bundle-root references, path-field graph edges, source footnotes, unknown types and extension keys, and reserved index/log files. Inline Attested Computation contracts are reported as readiness only: this application does not execute computations or attest runtime receipts. Existing unversioned and v0.2 bundles keep the path-field fallback allowed by OKF.

>  **Full MCP integration guide:** See **[LLMWikiNG MCP Server — Integration & Tool Reference](wikis/main/mcp-server-integration.md)** for a per-tool reference and client setup examples.

###  Enable & Configure MCP Server

The MCP server is enabled by default. You can configure it in two ways:

1. **Via Web UI (Recommended):** Go to `Settings -> MCP` in the Web interface to enable the server and configure its MCP/API authentication keys. Server settings are persisted in `config.json`.
2. **Via Environment Variables:** Set the following variables in your environment before startup:

```bash
# Enable MCP (Default: true)
ENABLE_MCP_SERVER=true

# Set API Key for AI Agents
LLMWIKING_MCP_KEY=your_secure_mcp_key_2026
```

Restart the application. The server now exposes two endpoints:
- **SSE Channel:** `http://localhost:8080/LLMWikiNG/mcp/sse`
- **Streamable HTTP Endpoint:** `http://localhost:8080/LLMWikiNG/mcp/http`

The server supports MCP Python SDK 1.x and 2.x. SDK 2.x uses `MCPServer` and configures HTTP transport options when building the ASGI app. After deploying code changes, install `requirements.txt` in the free-threaded runtime and restart the server. EPUB text extraction uses the Python standard library; PDF ingestion uses `pdftotext` from Poppler (included in the Docker image after rebuilding).
- **Message Channel:** `http://localhost:8080/LLMWikiNG/mcp/messages`

### [CLI] Client Integration (Cursor, OpenCode & Antigravity `agy`)

The LLMWikiNG MCP server can be used by any standard MCP client. Here are the configuration details for supported environments:

#### 1. Cursor
Add a new server in Cursor under *Settings → Features → MCP*:

| Field | Value |
|------|------|
| Name | LLMWikiNG-OKF |
| Type | SSE |
| URL | `http://localhost:8080/LLMWikiNG/mcp/sse` |
| Headers | `{"X-MCP-Key": "your_secure_mcp_key_2026", "X-API-Key": "your_database_api_key"}` |

#### 2. OpenCode
Add the MCP server under the `"mcp"` key in your global (`~/.config/opencode/opencode.json`) or project-level (`opencode.json` in project root) configuration file:

```json
{
  "mcp": {
    "llmwiking-okf": {
      "type": "remote",
      "url": "http://localhost:8080/LLMWikiNG/mcp/sse",
      "enabled": true,
      "headers": {
        "X-MCP-Key": "your_secure_mcp_key_2026",
        "X-API-Key": "your_database_api_key"
      }
    }
  }
}
```

Alternatively, add the server interactively via the terminal:
```bash
opencode mcp add
```

#####  OpenCode Slash Commands (`.opencode/command/`)

For **`/` autocomplete** in OpenCode's chat, copy the `.opencode/command/` directory from this project into your project:

```bash
# In your OpenCode project:
cp -r pfad/zu/LLMWikiNG/.opencode/command/ .opencode/command/
```

After restarting OpenCode, type `/` in chat to see the available LLMWikiNG commands:

| Command | Description |
|---------|-------------|
| `/wikis` | List all wikis |
| `/read` | Read a wiki page |
| `/write` | Create a wiki page |
| `/search` | Full-text search |
| `/status` | Show system status |
| `/update` / `/update-lwk` | Run a system update |
| `/user-edit` | Edit a user |
| `/tailscale-status` | Show Tailscale status |
| … | See `.opencode/command/` for the remaining command files |

> **Note:** OpenCode loads MCP Prompts (via `list_prompts`) as AI hints, but does **not** show them in the `/` chat autocomplete by default. Use the `.opencode/command/` files above for native `/`-support.

#### 3. Antigravity CLI (`agy`) & Antigravity IDE
Both the `agy` CLI tool and the Antigravity IDE can consume global or local MCP servers.

Add the configuration to your global MCP configuration file `~/.gemini/config/mcp_config.json` (or workspace-specific under `.agents/mcp_config.json`):

```json
{
  "mcpServers": {
    "llmwiking-okf": {
      "type": "http",
      "url": "http://localhost:8080/LLMWikiNG/mcp/http",
      "headers": {
        "X-MCP-Key": "your_secure_mcp_key_2026",
        "X-API-Key": "your_database_api_key"
      }
    }
  }
}
```
The configured tools will then be automatically available to the agent inside `agy`.

> [!IMPORTANT]
> **Security Recommendation:** It is highly recommended to create a dedicated, low-privilege user account and a specific API key for each AI agent/client (in the WebUI under *Settings -> Users / Keys*) instead of sharing main administrator credentials or using the global config key. Additionally, you can create per-user MCP keys with fine-grained tool permissions under *Settings -> Keys -> MCP Keys*. Each MCP key is tied to a specific user and can be restricted to a subset of tools (e.g., read-only access). This ensures clean, isolated audit logs and sensible permission boundaries for each agent.

####  Copy-Paste AI Configuration Prompt
You can copy and paste the following instruction directly into your AI assistant (e.g., Cursor Chat, Claude Code, OpenCode, or agy) to tell it to configure itself:
```text
Please configure yourself to connect to the LLMWikiNG MCP server. Use Streamable HTTP at http://localhost:8080/LLMWikiNG/mcp/http or SSE at http://localhost:8080/LLMWikiNG/mcp/sse. Include the headers 'X-MCP-Key' set to '<YOUR_MCP_SERVER_KEY>' and 'X-API-Key' set to '<YOUR_AGENT_API_KEY>'. In OpenCode, add the remote server under 'mcp' with 'headers'. In Antigravity (agy), add it under 'mcpServers' with type 'http'.
```

### [LIST] Available MCP Tools (61 Tools)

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
| `okf_context_pack` | Builds a bounded, source-attributed context from Matrix/FTS-ranked pages |
| `okf_maintenance_audit_status` | Reads the latest scheduled all-wiki structural/source-freshness audit |
| `okf_matrix_search` | Searches the persistent Matrix full-text index |
| `okf_matrix_ingest` | Adds or updates a document directly in the Matrix index |
| `okf_wiki_stats` | Shows wiki statistics |
| `okf_graph` | Visualizes the knowledge graph |
| `okf_lint` | Runs a wiki health check (orphans, tag checks, word count, and cross-linking suggestions) |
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

### Consolidating ingested knowledge and packing agent context

Ingest stores the new source-backed page first; it does not silently rewrite other concepts. After a successful Web UI ingest, choose **Find related pages and prepare agent prompt**. The result contains a bounded set of relevant existing pages, source metadata, a token estimate, and a copyable prompt. Give that prompt to an MCP-capable agent to read the full pages and archived originals, add useful reciprocal Markdown links, and update existing summaries only where the evidence supports the change. Preserve source dates and conflicting versions; leave unresolved disagreements in the claim-review queue. The Web UI makes the review step explicit because similarity is not proof that two claims agree.

Agents can request the same bounded context directly:

```text
okf_context_pack(query="<new topic and key terms>", wiki="main", max_tokens=4000, hops=1, limit=8)
```

REST clients use `POST /api/v1/wikis/<wiki>/context-pack` with the same JSON fields. The response includes selected excerpts, page IDs, source records, `used_tokens`, and `token_count_kind`. Context packing uses the indexed Matrix/FTS retrieval path without constructing the full MAGMA graph or repeating a second corpus scan. When Matrix shards are unavailable, the existing local-search fallback may scan the selected wiki. The legacy `hops` argument is accepted and clamped for client compatibility, but the response reports `graph_traversal.used_hops: 0`; context packing intentionally avoids unbounded whole-graph traversal. The token count is a conservative, dependency-free estimate, **not** an exact count for a particular model tokenizer. Budgets are clamped to 128–12,000 estimated tokens and the result count is capped at 12. Excerpts are navigation aids: agents must read complete pages and cited originals before making factual edits.

LLMWikiNG runs a persisted all-wiki structural/source-freshness audit daily in a bounded background worker. Review the latest summary in the Web UI health-check page, through `GET /api/v1/maintenance/audit`, or with MCP `okf_maintenance_audit_status`; use `okf_lint` (or `GET /api/v1/wikis/<wiki>/lint`) for the complete current findings on a wiki. The audit identifies orphaned pages, missing/broken links, old page edits, changed archived sources, and citations for which a newer `last_modified` date has been recorded. These are structural and freshness signals. They do not prove a claim is false. Claim/source contradictions require an agent or reviewer to compare the exact claim with archived evidence, record a source-linked review, and leave genuinely ambiguous cases open. The weekly five-page spot-check is a sample, not a corpus-wide factual guarantee.

See the [Knowledge Maintenance and Agent Workflow](docs/knowledge-maintenance-workflow.md) for persistence, scheduling, ingestion follow-up, and operational limits.

### Auditing and repairing source attribution

#### How ingestion records sources

Every completed file, text, or webpage ingest records its timestamp in UTC and stores each source as an OKF `sources` entry in the page frontmatter. The page ends with a separate `## Sources` section containing the ingestion time and one reference per source. A source may be a submitted URL, a final redirected URL, an archived upload, or more than one of these. The archived original is kept under `raw/<wiki>/`; the Sources section links to that archive and any original web address. The page also has a concise summary in its `description` and `## Summary` fields, plus generated tags.

Example for a webpage with a redirect and an archived copy:

```yaml
---
type: Concept
title: Example article
description: A concise summary of the article's main point.
tags: [example, research, policy]
timestamp: 2026-12-07T12:30:00Z
ingested_at: 2026-12-07T12:30:00Z
generated:
  by: llmwiking/ingest
  at: 2026-12-07T12:30:00Z
sources:
  - id: source-123456789abc
    title: Example article
    resource: https://example.org/article
  - id: source-abcdef123456
    title: Archived copy: Example article
    resource: /raw/research/20261207T123000Z-a1b2c3d4-example.html
---

# Example article

## Summary

A concise summary of the article's main point.

## Content

Readable article content...

---

## Sources

- Ingested at (UTC): 2026-12-07T12:30:00Z
- [Example article](https://example.org/article)
- [Archived copy: Example article](/LLMWikiNG/raw/research/20261207T123000Z-a1b2c3d4-example.html)
```

The IDs, titles, URLs, archive filename, and timestamp above are illustrative. Ingestion generates real values from the actual source; agents must not copy example citations into wiki pages.

When a source provides a trustworthy revision date, retain it as `last_modified` on that individual `sources` entry. LLMWikiNG displays this date in the Sources footer, page assessment, REST response, and MCP concept read. Lint also compares exact source resource URIs across the selected wiki and flags a citation when another page records a later `last_modified` value. This is a review hint only: the application does not fetch remote sources to detect changes and a later recorded date does not prove that the source's content changed or that a claim is wrong. Reviewers and agents should read both archived source versions before updating a claim.

Use the MCP prompt `/sources-audit all` to review every eligible page in every wiki. The prompt calls `okf_audit_sources` with bounded pagination, reads pages and relevant raw originals, and updates pages only when it can verify a source. For one wiki, use `/sources-audit <wiki-slug>`.

The audit reports `source_status` as `complete`, `missing`, `missing_metadata`, or `missing_footer`, along with the source records currently stored on each page. `okf_audit_sources(wiki="all", limit=100, offset=0)` includes complete and incomplete pages; increase `offset` by `limit` until all `total` records have been read. `okf_list_pages_without_sources` remains the compact missing-only query. REST clients can use `GET /api/v1/sources/missing?wiki=all&include_complete=true&limit=100&offset=0`. In the Web UI, open **Source attribution** (`/sources/missing?wiki=all`) and enable **Show complete pages too** to inspect and edit citations across all wikis.

The MCP key needs wiki read, wiki write, and raw-source read permissions for the full repair workflow. Agents must read matching raw originals with `okf_read_raw` before adding a citation, preserve all verified references (multiple sources per page are supported), and never invent a URL or infer a source from a title. Unverifiable pages should remain unchanged and be reported as unresolved. A structurally complete source footer confirms that metadata and the footer exist; it does not prove that every statement is factually correct. Re-run the paginated audit after updates to confirm the final status counts.

Example prompt for an existing installation (run through an MCP-capable agent):

```text
Audit and update source references for every eligible knowledge page in every wiki.
Call okf_audit_sources(wiki="all", limit=100, offset=0), then fetch every page of results until all records are reviewed. For each page with status missing, missing_metadata, or missing_footer, read the full concept and inspect the relevant original using okf_list_raw and okf_read_raw. If an existing Sources footer contains exact references, preserve them. Add only references that the original source confirms, using okf_update_page_sources with every verified source for that page. Keep multiple sources when applicable. Never invent or guess URLs or cite a source based only on a title. Leave pages with no verifiable source unchanged and list them as unresolved. Finally rerun the complete paginated audit and report pages scanned, status counts, updated pages, unresolved pages, and errors. A complete metadata/footer status is not a claim that every statement was independently fact-checked.
```

The agent needs MCP read access, page-source write access, and raw-source read access. `/sources-audit all` provides the same workflow as an MCP prompt.

#### Reviewing claim/source mismatches

The source coverage audit above checks whether source metadata and a final Sources section exist. It does **not** determine whether each claim agrees with its citation. Claim-level reconciliation is a separate, evidence-driven workflow. Open **Claim review** (`/sources/review`) in the Web UI to inspect the queue, file a specific report, or record a resolution. The API exposes a paginated queue and page-level flag/resolve operations; MCP exposes queue, flag, and resolve tools plus `/sources-review [wiki|all]` for agents.

See [the administrator and agent workflow](docs/source-review-workflow.md) for request examples, permissions, and resolution limits.

Each report stores the exact claim, why it may conflict with the source, source IDs, UTC flag time, and reporting actor in the page's `source_reviews` OKF extension field. To resolve one, an agent must read the page and original source, correct or qualify the page only with facts the source supports, preserve the source references (use their IDs in claim footnotes where practical), save and read the page again, then record the resolution type, explanation, actor, and supporting source IDs. The resolver rejects a report if page content and source metadata are both unchanged since flagging or the evidence IDs are not attached to that page. Resolved reports remain in page metadata and can be retrieved with `status=resolved` or `status=all`.

If the source does not support a reliable correction, or credible sources conflict, the agent must leave the report open and state what remains uncertain for a person to decide. A machine resolution is recorded as an agent action; it is not represented as a human review or a guarantee that every claim on the page is correct.

LLMWikiNG now prepares a random weekly five-page sample in a bounded background worker and stores the sample and outcomes in persistent SQLite data. Open **Weekly spot-check** in the Web UI to inspect archived originals, record human findings, and copy an MCP fact-check prompt. REST clients can read GET /api/v1/sources/spot-checks/current and submit results to POST /api/v1/sources/spot-checks/{item_id}/result. MCP provides okf_list_weekly_claim_spot_check and okf_record_weekly_claim_spot_check. An unflagged mismatch recorded through these interfaces opens an evidence-linked Claim review item. See the [weekly claim spot-check procedure](docs/weekly-claim-spot-check.md) for sampling limits and interpretation.

Example agent workflow:

```text
Call okf_list_source_reviews(wiki="all", status="needs_human_review", limit=100, offset=0) and paginate through all findings. For each one, read the full concept and the cited original with okf_read_raw. Compare the exact claim with the source. If the source supports a correction or qualification, update only that claim, preserve all valid source records, and add the source ID as a claim footnote where appropriate. Read the saved page back, then call okf_resolve_source_review with resolution_type="corrected" or "qualified", a concise explanation of the change, and the supporting source IDs. If evidence is insufficient or conflicting, do not resolve it; leave it open and report the uncertainty for human review. Report agent resolutions separately from unresolved findings and human decisions.
```

### [FAST] MCP Prompts — Slash Commands

The server exposes MCP Prompts as reusable agent instructions. Whether a client lists them or presents them as slash commands depends on that client; all MCP tools can also be called directly.

> **Client support:**
> - **AGY / Claude Code:** Support `list_prompts` natively — slash commands appear in autocomplete.
> - **OpenCode:** Uses `.opencode/command/` files for `/` autocomplete. Copy the `command/` folder from this project (see section above) or the MCP tools are still available for the AI to call directly.
> - **Cursor:** Does not support slash commands via MCP prompts. Use MCP tools directly.
> - **Other clients:** Call the underlying MCP tools directly (e.g. `okf_run_update()` instead of `/update`).

**[WIKI] Wiki Management**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/wikis` | — | `okf_list_wikis()` |
| `/wiki-create` | `<name> [slug] [desc]` | `okf_create_wiki()` |
| `/wiki-update` | `<wiki> [name] [desc] [new_slug]` | `okf_update_wiki()` |
| `/wiki-delete` | `<wiki>` | `okf_delete_wiki()` |

**[DOC] Page Management**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/pages` | `[wiki] [type_filter]` | `okf_list_pages()` |
| `/read` | `<slug> [wiki]` | `okf_read_concept()` |
| `/write` | `<slug> <title> <content> [wiki]` | `okf_write_concept()` |
| `/page-delete` | `<slug> [wiki]` | `okf_delete_page()` |
| `/export` | `<slug> [wiki]` | `okf_export_page()` |
| `/pending` | `[wiki]` | `okf_list_pending()` |
| `/ingest` | `[wiki]` | `okf_process_pending()` |
| `/ingest-text` | `<text> [wiki] [title]` | `okf_ingest_text()` |
| `/ingest-file` | `<server-path> [wiki] [title]` | `okf_ingest_file()` |
| `/ingest-url` | `<url> [wiki] [title]` | `okf_ingest_url()` |
| `/wiki-okf-metadata` | `<wiki> [title] [description] [license]` | `okf_update_bundle_metadata()` |
| `/sources-audit` | `[wiki or all]` | `okf_audit_sources()` plus verified updates via `okf_update_page_sources()` |
| `/sources-review` | `[wiki or all]` | `okf_list_source_reviews()` and evidence-based reconciliation tools |
| `/weekly-claim-spot-check` | — | Samples five pages, compares claims with archived originals, and records provisional outcomes |

**[SEARCH] Search & Analysis**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/search` | `<query> [wiki]` | `okf_search()` |
| `/stats` | `[wiki]` | `okf_wiki_stats()` |
| `/graph` | `[wiki]` | `okf_graph()` |
| `/lint` | `[wiki]` | `okf_lint()` |
| `/maintenance-audit` | — | `okf_maintenance_audit_status()` |
| `/matrix-search` | `<query> [wikis] [limit]` | `okf_matrix_search()` |
| `/context-pack` | `<query> [wiki] [max_tokens]` | `okf_context_pack()` |
| `/matrix-ingest` | `<wiki> <doc_id> <title> <content> [sources]` | `okf_matrix_ingest()` |

**[PKG] Raw Sources**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/raw-list` | — | `okf_list_raw()` |
| `/raw-read` | `<filename>` | `okf_read_raw()` |

**[CFG] System**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/status` | — | `okf_system_status()` + `okf_cache_stats()` + `okf_check_update()` |
| `/sync` | `[wiki]` | `okf_system_sync()` |
| `/audit` | `[limit] [action] [username]` | `okf_audit_logs()` |
| `/cache` | — | `okf_cache_stats()` |
| `/cache-clear` | — | `okf_cache_clear()` |

**[USERS] Users**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/users` | — | `okf_list_users()` |
| `/user-create` | `<username> <password> [role]` | `okf_create_user()` |
| `/user-edit` | `<username> [new_username] [password] [role] [active]` | `okf_update_user()` |
| `/user-delete` | `<username>` | `okf_delete_user()` |

** API & MCP Keys**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/api-keys` | — | `okf_list_api_keys()` |
| `/api-key-create` | `<name>` | `okf_create_api_key()` |
| `/api-key-delete` | `<key_id>` | `okf_delete_api_key()` |
| `/mcp-keys` | — | `okf_list_mcp_keys()` |
| `/mcp-key-create` | `<name> [allowed_tools]` | `okf_create_mcp_key()` |
| `/mcp-key-delete` | `<key_id>` | `okf_delete_mcp_key()` |

**[PKG] Backups**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/backups` | — | `okf_list_backups()` |
| `/backup` | — | `okf_create_backup()` |
| `/restore` | `<filename>` | `okf_restore_backup()` |

**⬇ Update**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/check-update` | — | `okf_check_update()` |
| `/update` | — | `okf_run_update()` |
| `/update-lwk` | — | `okf_run_update()` |
| `/updatelwk` | — | `okf_run_update()` |

**[SEC] Tailscale**

| Slash Command | Arguments | Maps to |
|---------------|-----------|---------|
| `/tailscale-status` | — | `okf_tailscale_status()` |
| `/tailscale-save` | `[hostname] [proxy_target] [auth_key]` | `okf_tailscale_save()` |
| `/tailscale-setup` | `<auth_key> [hostname] [funnel]` | `okf_tailscale_setup()` |
| `/tailscale-apply` | — | `okf_tailscale_apply()` |
| `/tailscale-cert` | — | `okf_tailscale_cert()` |
| `/tailscale-reset` | — | `okf_tailscale_reset()` |

The server currently registers 55 MCP prompts. Use `prompts/list` to query the live names and `prompts/get` to fetch their current templates; client support for displaying them as slash commands varies.


### [DOC] OKF v0.3 Document Format

New wiki concepts use the Open Knowledge Format. Reserved index/log files and Markdown files without a `type` follow their own rules:

```markdown
---
type: Concept
title: MCP Architecture 2026
description: Technical specification of the SSE-based protocol
tags: [backend, mcp, security]
generated:
  by: llmwiking/web
  at: "2026-12-07T12:00:00Z"
sources:
  - id: mcp-spec
    resource: https://modelcontextprotocol.io/specification/
    title: Model Context Protocol specification
status: stable
---

# MCP Architecture 2026

This is where the free-form, human-readable Markdown body begins.

An attributable claim cites the matching source ID with a footnote, for example [^mcp-spec].

[^mcp-spec]: Model Context Protocol specification
```

`generated.at` records the last meaningful content change; `verified` records an independent review. Paths may be relative to the concept directory or start with `/` for the bundle root. New concepts include a non-empty `type`; bundle-root `index.md` may declare `okf_version`, title, description, and license.

> **`content_hash`** – SHA-256 of the page body (first 16 hex chars), updated on every save by all write paths (Web Editor, MCP `okf_write_concept`, API). Enables **conflict detection**: if the stored hash differs from the incoming content, the write is rejected with an error prompt.
>
> **`updated_by`** – Records the write source: `web` (browser editor), `mcp` (AI agent), `cli` (wiki.sh).

---

## [START] Getting Started

### 1. Install Prerequisites
Make sure the following tools are installed on your system:
*   `bash`, `ripgrep` (`rg`), `jq`
*   **Free-threaded CPython 3.15t** (`Py_GIL_DISABLED=1`, GIL disabled at runtime) with `aiosqlite` (Matrix full-text search, no external search binary required). Run `./bootstrap_free_threaded.sh` once to install the dedicated `.runtime/venv315t`; `./start.sh` verifies the interpreter and fails fast if an extension enables the GIL. Docker installs the same free-threaded runtime.
*   [Ollama](https://ollama.com/) (for local summaries, by default with `llama3.2:3b`)

### 2. Initialize the Wiki
Run the following command in the project directory:
```bash
./bootstrap_free_threaded.sh
chmod +x wiki.sh
./wiki.sh init
```

### 3. Add a Source (Ingest)
```bash
./wiki.sh ingest path/to/your/note.md
```

### 4. Reset Server & Workspace (Factory State)
To reset the entire wiki to its shipped state and irreversibly delete all personal pages, raw data, and exports:

**Via CLI (wiki.sh):**
```bash
./wiki.sh reset              # Requires manually typing 'RESET' to confirm
./wiki.sh reset --yes        # Performs the reset non-interactively (without prompt)
```

**Via server starter (start.sh):**
```bash
./start.sh --reset           # Requires manually typing 'RESET' to confirm
./start.sh --reset -y        # Performs the reset non-interactively (without prompt)
```

The CLI reset removes content from its selected wiki, all raw sources, and all exports. `start.sh --reset` clears all wiki directories under `wikis/`, all raw sources and exports, user/key data, and the Matrix index, then recreates the default `wikis/main/` bundle. Both operations are destructive; preserve any required data before running them.

---

## [START] FastAPI Backend (full port of `llmWiki.py`)

The active web server uses **FastAPI**; the former Flask entry point is not part
of this repository. HTML routes use the existing Jinja2 templates, alongside
the REST and MCP interfaces.

### Starting

```bash
pip install -r requirements.txt
./start.sh                 # launches with the verified free-threaded runtime
```

*   Web interface: http://localhost:8080/LLMWikiNG/
*   Default wiki: http://localhost:8080/LLMWikiNG/wiki/main/
*   The CLI parameters `--port/-p`, `--host/-H`, `--debug/-d`, `--lang/-l`
    are supported by `run.py` and `start.sh`.

### Structure

```
run.py                      # Entry point (adds backend/ to path, calls main.main)
backend/
├── main.py                 # create_app() + main() (argparse, uvicorn), mounts all routers + MCP
├── web.py                  # Jinja2Templates, render(), abort/redirect, base_context()
├── core/
│   ├── config.py           # BASE_PATH, paths, multi-wiki, i18n, MCP-Config
│   ├── security.py         # Argon2 hashing, signed sessions, API-key management
│   └── storage.py          # JSON store for users & API keys (data/)
├── api/
│   ├── deps.py             # get_current_user, require_login, require_admin, get_api_user
│   └── routes/
│       ├── pages.py        # ALL HTML routes (under BASE_PATH)
│       ├── auth.py         # /login, /logout, /users, /api-keys
│       ├── api.py          # /api/v1/* (JSON, key-protected)
│       └── mcp.py          # MCP server (OKF v0.3 concepts, HTTP + SSE)
└── services/               # wiki, markdown, search, sync, graph, lint,
                            #   analytics, editor, email_sender (all multi-wiki capable)
templates/                  # Jinja2 templates (Tailwind v4, responsive, dark mode)
static/                     # static assets (css/tailwind-build.css, js/*, graph engine)
wikis/<name>/               # multi-wiki storage (wiki/ → wikis/main/ on migration)
data/                       # users.json, api_keys.json, mcp_keys.json
```

### Frontend (Tailwind CSS v4)

The CSS is built via a CSS-first pipeline (Tailwind v4, `@theme` with oklch design tokens,
dark mode, container-capable):

```bash
cd frontend && npm install && npm run build   # produces static/css/tailwind-build.css
```

`base.html` includes exclusively `static/css/tailwind-build.css`; all
JS is located as ES modules under `static/js/` (app.js, navigation.js, auth.js, editor.js, graph.js …).

##  Docker & UGreen NAS Deployment

The project provides direct support for Docker and is explicitly optimized for **UGreen NAS (UGOS)** to ensure out-of-the-box compatibility.

### UGreen NAS (UGOS) Setup
The `Dockerfile` contains container paths only; NAS bind mounts are defined by the standard [`docker-compose.yml`](docker-compose.yml). Its default paths now point to the existing UGOS directory `/volume1/docker/llmwiking-llmwiking-1/` and its `app_data/`, `app_wikis/`, `app_raw/`, `app_output_docs/`, `config_tailscale/`, and `var_lib_tailscale/` subdirectories. Long bind syntax sets `create_host_path: false`, so Compose fails if a source directory is missing instead of silently creating an empty one. The container entrypoint also checks the wiki registry and main index before starting, and refuses to serve an empty or incorrect mount.

#### Importing a Versioned Container Archive (`.tar`)
After every in-container self-update, rebuild or load the updated image and recreate the container. The updater changes files in the running container's writable layer and restarts its process, but Docker still uses the original image on a later recreation; a restart alone does not deploy the updated image or its system/runtime dependencies. Keep the host-mounted data directories so your wikis, accounts, configuration, and indexes persist.

If you received a pre-built release archive (e.g., `docker-exports/llmwiking-v3.3.2.3-<sha>-py315.tar`, based on `python:3.15-slim` with `PYTHONUTF8=1` and `/LLMWikiNG/login` healthcheck):
```bash
sha256sum -c llmwiking-v3.3.2.3-<sha>-py315.tar.sha256
docker load -i llmwiking-v3.3.2.3-<sha>-py315.tar
docker compose up -d --no-build
```

The standard Compose service publishes host port 8082 to container port 8080 and mounts the existing NAS directories listed above. Recreating the container reuses those same paths; do not remove the host directories when replacing the container. If an older container has backups only in its writable layer, copy `/app/backups` to the host before removing that old container.

### Local Development / Alternative Host Setup
For another host or a local development copy, make a separate local Compose override and change the six bind source paths there. The standard file intentionally keeps the NAS paths fixed so an inherited shell or `.env` value cannot redirect the container to another directory. The startup data guard is enabled by default for this data-preserving deployment; set `LLMWIKI_REQUIRE_EXISTING_WIKI=0` only when intentionally initializing a new, empty wiki.

1. Make a separate local copy of `docker-compose.yml` and change its six host source paths to your local data directories. For a fresh, empty development wiki, set `LLMWIKI_REQUIRE_EXISTING_WIKI=0` in that local Compose copy.
2. Run your local compose setup:
   ```bash
   docker compose -f docker-compose.local.yml up --build
   ```

## [CFG] Configuration

The settings of the LLM backend can be controlled via environment variables or stored directly in the configuration `.agy.yaml`:

```bash
# Example: use a different model or backend
LLM_BACKEND=ollama OLLAMA_MODEL=llama3.2:3b ./wiki.sh ingest file.md
```

*   `LLM_BACKEND`: `ollama`, `agy`, or `opencode` (default: `ollama`)
*   `OLLAMA_MODEL`: The model to use (default: `llama3.2:3b`)

###  The Cryptographic Secret (`secret_key` in `config.json`)
The system uses a central password (the *secret*) to secure your login sessions (session cookies) and to store your API keys encrypted in the database.

The secret is automatically generated upon the first administrator creation and saved persistently in the `config.json` file (under the key `secret_key`). It is loaded exclusively from `config.json`, ensuring consistency across container rebuilds and server restarts.

To view or rotate this secret, log in as an administrator, navigate to **Settings** -> **Backup & Restore**, enter your password, and select either:
- **Reveal**: To display the active secret in plain text.
- **Regenerate**: To securely generate and persist a new random system secret.

> [!WARNING]
> If you rotate the secret, already generated API keys can no longer be decrypted and active user sessions are terminated. 

#### [LIST] Steps to follow after changing the secret:
1. **Re-Login**: All active sessions are immediately invalidated. You will be redirected to the login page. Log back in with your username and password.
2. **Recreate API Keys**: Go to **Settings** -> **API Keys**. Your old keys will show decryption errors since they were encrypted with the old secret. Click **"[DEL] Delete all API keys"** or **"[DEL] Delete all MCP keys"** (confirming with your password) and create new ones.
3. **Update Client Scripts**: Update any scripts, cron jobs, or curl integrations that query the API with the newly generated API keys.
4. **Restore Existing Installations**: If you updated a running installation that used a different secret in `docker-compose.yml`, copy the old secret string and paste it into `config.json` under `"secret_key"` (or reveal the new secret in the WebUI and recreate your API keys).

### [PKG] Self-Update

The project contains an integrated update function:

```bash
./update.sh            # Full self-update from GitHub
./update.sh --check    # Only check if an update is available
./wiki.sh update       # Update via CLI
```

For Docker deployments, this updates the files in the current container only. After the update finishes, deploy the new image and recreate the container (for a local build: `docker compose up -d --build --force-recreate`; for a supplied archive: `docker load -i <archive>.tar` followed by `docker compose up -d --no-build --force-recreate`). Restarting the old container is insufficient because it remains based on the old image.

The update script (Git-based):
- Creates an **automatic backup** before the update
- Fetches `origin/main`, updates the repository with `git reset --mixed`, then restores tracked files from the target commit while leaving `config.json` out of the code replacement
- Automatically stashes local changes (if needed: `git stash pop`)
- Protects **wiki pages (`wikis/`), raw sources (`raw/`), exports (`output_docs/`), SMTP configuration (`config.json`), and LLM settings (`.agy.yaml`)**
- Writes the current update run output to `data/update.log`

---

## [FAST] Project Matrix – Persistent Full-Text Search

Since v3.0.0 LLMWikiNG ships a persistent full-text index built on **SQLite shards** (FTS5) as its primary search engine (no external search binary required). Documents are distributed over configurable shards (`<wiki>_shard_NNN.db`) under `data/matrix/`, tracked centrally in `data/matrix/registry.db`. Writes are queued through an asynchronous worker.

### Configuration

Matrix is enabled by default (`enable_matrix: true` in `config.json`). The index is stored under `data/matrix/` and persists across container recreations when that directory is mounted. The application reads `MATRIX_DATA_ROOT`, `MATRIX_SHARDS`, and `MATRIX_MAX_CONCURRENT_READS` from the environment.

The current indexer uses WAL, `synchronous=FULL`, a 5-second busy timeout, and bounded WAL checkpoints. `SQLITE_JOURNAL_MODE`, `SQLITE_SYNCHRONOUS`, and the similarly named nested `matrix` settings in `config.json` are not currently consumed by the Matrix indexer, even though the compose file exports the first two variables. Do not rely on those values to change runtime pragmas. SQLite WAL should not be assumed to work on arbitrary network filesystems.

Matrix search retains bounded result, shard-path, and Bloom metadata caches. The default `ram_cache_ttl_seconds` is 18000 (five hours); adjust it in **Settings → Matrix** from 0 to 1440 minutes. A value of `0` disables RAM retention after each operation. The settings page shows estimated cache use and provides **Flush RAM caches**. These figures estimate Python cache payloads; they are not process RSS measurements. Result-cache freshness remains capped at seven seconds.

Each shard has an 8 KiB `.bloom` sidecar. A bounded startup worker backfills sidecars for existing shards one at a time; the Matrix settings page and authenticated `/api/v1/matrix/stats` endpoint expose progress. Bloom metadata is only a shard-pruning hint: text search uses OR semantics, so a shard is skipped only when none of the query terms can occur there. Missing, stale, corrupt, or unsafe sidecars cause a full search of that shard. **No query terms are excluded.**

Ingest uses a bounded asynchronous queue and batches compatible writes to the same shard in a WAL transaction. The implementation and current live measurements, including remaining latency limits, are described in [Matrix search RAM management and sidecar backfill](docs/matrix-search-ram-and-backfill.md).

### Bootstrap

Rebuild the Matrix index for the selected wiki (`main` by default) with the CLI, or for all wikis with the bootstrap script:

```bash
./wiki.sh matrix-rebuild            # current wiki (main by default)
./wiki.sh --wiki research matrix-rebuild
./.runtime/venv315t/bin/python scripts/bootstrap_matrix.py               # all wikis
./.runtime/venv315t/bin/python scripts/bootstrap_matrix.py --wiki main   # one wiki
```

Once enabled, file watchers index changes incrementally and `/search` (UI + API + MCP) serves results from the matrix index, falling back to the legacy local search.

### API endpoints (under `${BASE}/api/v1/matrix`)

| Method | Path | Description |
|--------|------|-------------|
| GET / POST | `/search?q=...&wikis=main&limit=30` | Full-text search with FTS5 ranking, optional tag filter |
| POST | `/ingest` | Queue a document for indexing (202) |
| POST | `/ingest/bulk` | Queue multiple documents |
| DELETE | `/document/{wiki_id}/{doc_id}` | Remove a document (admin) |
| GET | `/stats` | Shard count, index size, queue, rebuild/backfill progress, and estimated cache occupancy |
| GET | `/health` | Registry + shard readability probe |
| POST | `/rebuild?wiki_id=all` | Full background re-index (admin) |
| POST | `/prune` | Remove registry entries whose files are gone (admin) |

MCP tools: `okf_matrix_search` (wiki_read) and `okf_matrix_ingest` (wiki_write). Matrix ingest requires one or more verifiable `sources` and indexes a final `## Sources` block with the document.

---

## [LIC] License

This project was created by **ZeroDot1** and is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. You may copy, modify, and distribute the code, but must ensure that when provided over a network (Software as a Service), the modified source code is made available to users free of charge.

Special thanks to [tevsa](https://github.com/tevsa) for the great idea and support in realizing this project. See the [LICENSE](LICENSE) file for more details.
### Audit Logging and Reverse-Proxy IPs

Audit categories for authentication, API keys, auditing, and MCP always remain
enabled. Other categories can still be disabled through
`audit_disabled_categories`. For the correct client IP behind a reverse proxy,
set `LLMWIKI_TRUSTED_PROXY_IPS` to a comma-separated list of IPs or CIDRs.
Without this variable, `X-Forwarded-For` and `X-Real-IP` are not trusted.

---

###  Support this project

I invest a lot of **time, money, and passion** into the development of LLMWikiNG. Since this project is completely open-source, local, and ad-free, any support — no matter how small — helps me tremendously to continue development and implement new features!

If you would like to support my work, feel free to take a look at my **[Amazon wishlist](https://www.amazon.de/hz/wishlist/ls/WRMQJT0MKFEL/)**. Every contribution is greatly appreciated! Thank you!
