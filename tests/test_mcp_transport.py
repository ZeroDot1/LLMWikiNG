"""Exercise the real MCP HTTP transport rather than only tool functions."""

import json

import pytest

pytest.importorskip("mcp")

from api.routes.mcp import mcp_server

if mcp_server is None:
    pytest.skip("mcp_server not initialized", allow_module_level=True)

REGISTERED_TOOLS = [tool.name for tool in mcp_server._tool_manager.list_tools()]
ON_DEMAND_CORE_TOOLS = {
    "okf_discover_tools", "okf_call_tool", "okf_matrix_search",
    "okf_matrix_ingest", "okf_read_concept", "okf_write_concept",
    "okf_list_wikis",
}


def call_discovered_tool(client, name, arguments=None):
    """Call a core tool directly and dispatch specialized tools on demand."""
    if name in ON_DEMAND_CORE_TOOLS:
        return rpc(client, "tools/call", {"name": name, "arguments": arguments or {}})
    return rpc(client, "tools/call", {
        "name": "okf_call_tool",
        "arguments": {"name": name, "arguments": arguments or {}},
    })


@pytest.fixture()
def rpc_client(sample_api_keys, monkeypatch):
    from fastapi.testclient import TestClient
    from main import create_app
    from api.routes.mcp import _MCP_SDK_V2, mcp_server

    # SDK 1.x managers are single-use; each isolated application needs its own.
    if not _MCP_SDK_V2:
        monkeypatch.setattr(mcp_server, "_session_manager", None)

    _, keys = sample_api_keys
    headers = {
        "X-API-Key": keys["raw_key"],
        "X-MCP-Key": "test_mcp_key_2026",
        "Accept": "application/json, text/event-stream",
    }
    with TestClient(create_app(), headers=headers) as client:
        yield client


def rpc(client, method, params=None):
    response = client.post("/LLMWikiNG/mcp/http", json={
        "jsonrpc": "2.0", "id": 1, "method": method, "params": params or {},
    })
    assert response.status_code == 200, response.text
    if response.headers.get("content-type", "").startswith("text/event-stream"):
        payload = json.loads(next(line[6:] for line in response.text.splitlines() if line.startswith("data: ")))
    else:
        payload = response.json()
    assert "error" not in payload, payload
    return payload["result"]


def test_initialize_and_discover_tools_over_http(rpc_client):
    result = rpc(rpc_client, "initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "transport-regression", "version": "1.0"},
    })
    assert result["serverInfo"]["name"] == "LLMWikiNG-OKF"
    tools = rpc(rpc_client, "tools/list")["tools"]
    from api.routes.mcp import mcp_server
    names = {tool["name"] for tool in tools}
    assert names == ON_DEMAND_CORE_TOOLS
    discovered = rpc(rpc_client, "tools/call", {
        "name": "okf_discover_tools", "arguments": {"query": "ingest_file"},
    })
    assert "okf_ingest_file" in str(discovered)
    discovered = rpc(rpc_client, "tools/call", {
        "name": "okf_discover_tools", "arguments": {"query": "ingest_url"},
    })
    assert "okf_ingest_url" in str(discovered)
    tools_by_name = {tool["name"]: tool for tool in tools}
    for tool_name in ("okf_read_concept", "okf_write_concept"):
        description = tools_by_name[tool_name].get("description", "")
        assert "OKF v0.3" in description
        assert "OKF v0.2" not in description


def test_mcp_key_can_be_reused_across_multiple_transport_requests(rpc_client):
    headers = {
        "X-API-Key": rpc_client.headers["X-API-Key"],
        "X-MCP-Key": "  test_mcp_key_2026  ",
        "Accept": "application/json, text/event-stream",
    }
    for request_id in range(5):
        response = rpc_client.post(
            "/LLMWikiNG/mcp/http",
            json={"jsonrpc": "2.0", "id": request_id, "method": "tools/list", "params": {}},
            headers=headers,
        )
        assert response.status_code == 200, response.text


def test_ingested_page_slug_parser_handles_cli_output():
    from api.routes.mcp import _extract_ingested_page_slug

    assert _extract_ingested_page_slug("[OK] Wiki-Seite: research/example-page.md\n") == "example-page"
    assert _extract_ingested_page_slug("\x1b[32m• Wiki-Seite: main/a-title.md\x1b[0m") == "a-title"
    assert _extract_ingested_page_slug("Ingest failed") is None


def test_write_read_and_delete_through_real_transport(rpc_client, tmp_project, monkeypatch):
    import services.sync
    import api.routes.mcp as mcp_mod

    monkeypatch.setattr(mcp_mod, "request_sync_background", lambda *a, **k: None)
    result = rpc(rpc_client, "tools/call", {"name": "okf_write_concept", "arguments": {
        "wiki": "main", "slug": "transport-check", "title": "Transport check",
        "content": "# Transport check\n\nUnique regression content for MCP HTTP.",
    }})
    assert not result.get("isError", result.get("is_error", False)), result
    assert (tmp_project / "wikis/main/transport-check.md").is_file()
    page_path = tmp_project / "wikis/main/transport-check.md"
    page_path.write_text(
        page_path.read_text(encoding="utf-8").replace(
            "type: Concept", "type: Concept\nx-owner: preserved"
        ),
        encoding="utf-8",
    )
    updated = rpc(rpc_client, "tools/call", {"name": "okf_write_concept", "arguments": {
        "wiki": "main", "slug": "transport-check", "title": "Transport check",
        "content": "# Transport check\n\nUpdated content for MCP HTTP.",
    }})
    assert not updated.get("isError", updated.get("is_error", False)), updated
    from services.okf import load_okf_frontmatter
    assert load_okf_frontmatter(page_path.read_text(encoding="utf-8")).metadata["x-owner"] == "preserved"
    read = rpc(rpc_client, "tools/call", {"name": "okf_read_concept", "arguments": {
        "wiki": "main", "slug": "transport-check",
    }})
    assert "Updated content for MCP HTTP" in str(read)
    rpc(rpc_client, "tools/call", {"name": "okf_delete_page", "arguments": {
        "wiki": "main", "slug": "transport-check",
    }})
    assert not (tmp_project / "wikis/main/transport-check.md").exists()


def test_all_registered_prompts_render(rpc_client):
    prompts = rpc(rpc_client, "prompts/list")["prompts"]
    assert prompts
    for prompt in prompts:
        arguments = {item["name"]: "mcp-test" for item in prompt.get("arguments", []) if item.get("required")}
        rendered = rpc(rpc_client, "prompts/get", {"name": prompt["name"], "arguments": arguments})
        assert rendered["messages"], prompt["name"]


def test_sources_audit_tool_and_prompt_cover_all_pages(rpc_client, tmp_project):
    from core.config import save_wiki_meta

    save_wiki_meta("main", "Main", "Test wiki")
    (tmp_project / "wikis" / "main" / "cited.md").write_text(
        "---\ntype: Concept\ntitle: Cited\nsources:\n  - resource: https://example.org\n---\n\n# Cited\n\n---\n\n## Sources\n\n- [Example](https://example.org)\n",
        encoding="utf-8",
    )
    audit = rpc(rpc_client, "tools/call", {"name": "okf_audit_sources", "arguments": {
        "wiki": "all", "limit": 500, "offset": 0,
    }})
    report = json.loads(audit["content"][0]["text"])
    assert report["include_complete"] is True
    assert report["status_counts"].get("complete", 0) >= 1

    prompt = rpc(rpc_client, "prompts/get", {
        "name": "sources-audit", "arguments": {"wiki": "all"},
    })
    prompt_text = prompt["messages"][0]["content"]["text"]
    assert "okf_audit_sources" in prompt_text
    assert "okf_read_raw" in prompt_text
    assert "Never invent or guess sources" in prompt_text


def test_source_review_tools_are_discoverable_and_prompt_requires_evidence(rpc_client):
    discovered = rpc(rpc_client, "tools/call", {
        "name": "okf_discover_tools", "arguments": {"query": "source_review"},
    })
    assert all(name in str(discovered) for name in (
        "okf_list_source_reviews", "okf_flag_source_review", "okf_resolve_source_review",
    ))
    prompt = rpc(rpc_client, "prompts/get", {"name": "sources-review", "arguments": {"wiki": "all"}})
    prompt_text = str(prompt)
    assert "original" in prompt_text.lower()
    assert "leave it open" in prompt_text.lower()
    assert "human" in prompt_text.lower()


def test_context_pack_mcp_tool_and_prompt_are_discoverable(rpc_client, monkeypatch):
    discovered = rpc(rpc_client, "tools/call", {
        "name": "okf_discover_tools", "arguments": {"query": "context_pack"},
    })
    assert "okf_context_pack" in str(discovered)

    async def fake_pack(wiki, query, **kwargs):
        return {"wiki": wiki, "query": query, "used_tokens": 24, "max_tokens": kwargs["max_tokens"], "pages": [], "context_markdown": "small context"}

    monkeypatch.setattr("services.magma_retrieval.pack_context_for_query", fake_pack)
    result = call_discovered_tool(rpc_client, "okf_context_pack", {
        "wiki": "main", "query": "matrix search", "max_tokens": 256,
    })
    assert "small context" in str(result)
    prompts = rpc(rpc_client, "prompts/list")["prompts"]
    assert "context-pack" in {prompt["name"] for prompt in prompts}
    prompt = rpc(rpc_client, "prompts/get", {"name": "context-pack", "arguments": {
        "query": "matrix search", "wiki": "main", "max_tokens": "256",
    }})
    assert "okf_context_pack" in str(prompt)
    configured_context = rpc(rpc_client, "prompts/get", {"name": "context-pack", "arguments": {
        "query": "matrix search", "wiki": "main",
    }})
    assert "configured token budget" in str(configured_context)
    assert "max_tokens=" not in str(configured_context)
    configured_search = rpc(rpc_client, "prompts/get", {"name": "matrix-search", "arguments": {
        "query": "matrix search", "wikis": "python-docs",
    }})
    assert "configured default" in str(configured_search)
    assert "limit=" not in str(configured_search)


def test_maintenance_audit_mcp_tool_and_prompt_are_discoverable(rpc_client, monkeypatch):
    monkeypatch.setattr(
        "services.maintenance_audit.get_latest_maintenance_audit",
        lambda wiki=None: {"status": "complete", "wikis": [{"wiki": wiki or "main"}]},
    )
    discovered = rpc(rpc_client, "tools/call", {
        "name": "okf_discover_tools", "arguments": {"query": "maintenance_audit_status"},
    })
    assert "okf_maintenance_audit_status" in str(discovered)
    result = call_discovered_tool(rpc_client, "okf_maintenance_audit_status", {"wiki": "main"})
    assert "complete" in str(result)
    prompt = rpc(rpc_client, "prompts/get", {"name": "maintenance-audit", "arguments": {}})
    assert "archived originals" in str(prompt).lower()
    assert "human review" in str(prompt).lower()

    monkeypatch.setattr("api.routes.mcp.run_lint", lambda wiki: {
        "orphans": [], "missing": [], "broken_links": [], "stale": [],
        "missing_raw": [], "missing_type": [], "no_tags": [], "short_pages": [],
        "changed_sources": [], "outdated_citations": [], "okf_format_issues": [],
        "issue_count": 0,
    })
    lint = rpc(rpc_client, "tools/call", {"name": "okf_lint", "arguments": {"wiki": "main"}})
    assert "Lint" in str(lint)


def test_source_review_tools_flag_list_and_resolve_over_http(rpc_client, tmp_project, monkeypatch):
    import api.routes.mcp as mcp_mod
    from services.sources import ensure_source_attribution

    monkeypatch.setattr(mcp_mod, "request_sync_background", lambda *a, **k: None)
    (tmp_project / "data" / "wikis.json").write_text('[{"slug":"main","name":"Main"}]', encoding="utf-8")
    # This fixture edits the metadata file directly rather than using
    # save_wiki_meta(), so explicitly refresh the process-local wiki catalog.
    from core.config import invalidate_wiki_list
    invalidate_wiki_list()
    page_path = tmp_project / "wikis" / "main" / "mcp-review.md"
    page_path.write_text(ensure_source_attribution(
        "---\ntype: Concept\ntitle: MCP review\n---\n\n# MCP review\n\nClaim to verify.\n",
        [{"id": "source-mcp", "resource": "https://example.org/mcp", "title": "MCP source"}],
    ), encoding="utf-8")
    flagged = rpc(rpc_client, "tools/call", {"name": "okf_flag_source_review", "arguments": {
        "wiki": "main", "slug": "mcp-review", "claim": "Claim to verify.",
        "reason": "Check against original", "source_ids": ["source-mcp"],
    }})
    assert not flagged.get("isError", flagged.get("is_error", False)), flagged
    listing = rpc(rpc_client, "tools/call", {"name": "okf_list_source_reviews", "arguments": {
        "wiki": "all", "status": "needs_human_review", "limit": 20, "offset": 0,
    }})
    assert "Claim to verify." in str(listing)
    import frontmatter
    post = frontmatter.loads(page_path.read_text(encoding="utf-8"))
    review_id = post.metadata["source_reviews"][0]["id"]
    page_path.write_text(page_path.read_text(encoding="utf-8").replace("Claim to verify.", "Qualified claim."), encoding="utf-8")
    resolved = rpc(rpc_client, "tools/call", {"name": "okf_resolve_source_review", "arguments": {
        "wiki": "main", "slug": "mcp-review", "review_id": review_id,
        "resolution_type": "qualified", "resolution": "Qualified to match source scope.",
        "source_ids": ["source-mcp"],
    }})
    assert not resolved.get("isError", resolved.get("is_error", False)), resolved


def test_wiki_rename_over_http(rpc_client, tmp_project):
    rpc(rpc_client, "tools/call", {"name": "okf_create_wiki", "arguments": {
        "name": "Transport rename", "slug": "rename-source",
    }})
    result = rpc(rpc_client, "tools/call", {"name": "okf_update_wiki", "arguments": {
        "wiki": "rename-source", "new_slug": "rename-target",
    }})
    assert (tmp_project / "wikis/rename-target/index.md").is_file(), result
    assert not (tmp_project / "wikis/rename-source").exists()


@pytest.mark.parametrize("slug", ["../../escaped", "index", "log", "ingestlater"])
def test_write_rejects_unsafe_and_system_slugs(rpc_client, tmp_project, slug):
    result = rpc(rpc_client, "tools/call", {"name": "okf_write_concept", "arguments": {
        "wiki": "main", "slug": slug, "title": "Invalid", "content": "Unsafe write", "force": True,
    }})
    expected = "Invalid or protected" if slug.startswith("..") else "Reserved OKF/system documents"
    assert expected in str(result)
    assert not (tmp_project / "escaped.md").exists()


def test_mcp_write_generates_tags(rpc_client, tmp_project, monkeypatch):
    import api.routes.mcp as mcp_mod
    import frontmatter

    monkeypatch.setattr(mcp_mod, "request_sync_background", lambda *a, **k: None)
    rpc(rpc_client, "tools/call", {"name": "okf_write_concept", "arguments": {
        "wiki": "main", "slug": "automatic-tags", "title": "Python programming",
        "content": "Python programming language supports programming automation and software development.",
    }})
    document = frontmatter.load(tmp_project / "wikis/main/automatic-tags.md")
    assert document["tags"]
    assert document["updated_by"] == "mcp"


def test_every_registered_tool_has_a_permission_group():
    from api.routes.mcp import mcp_server
    from core.config import MCP_TOOL_GROUPS

    grouped = {tool for group in MCP_TOOL_GROUPS.values() for tool in group["tools"]}
    registered = {tool.name for tool in mcp_server._tool_manager.list_tools()}
    assert grouped == registered - {"okf_discover_tools", "okf_call_tool"}


@pytest.mark.parametrize("wiki", ["main", ""])
def test_sync_reports_failed_index_instead_of_success(rpc_client, monkeypatch, wiki):
    from unittest.mock import AsyncMock

    import api.routes.mcp as mcp_mod
    import services.wiki as wiki_svc

    monkeypatch.setattr(mcp_mod, "list_wikis", lambda: [{"slug": "main"}])
    monkeypatch.setattr(wiki_svc, "run_sync_async", AsyncMock(return_value={
        "matrix": True, "index": False, "messages": ["index rebuild failed"],
    }))
    result = rpc(rpc_client, "tools/call", {"name": "okf_system_sync", "arguments": {"wiki": wiki}})
    assert "index rebuild failed" in str(result)
    assert "erfolgreich" not in str(result)


@pytest.mark.parametrize("role,tool", [("editor", "okf_create_api_key"),
                                     ("viewer", "okf_write_concept"),
                                     ("viewer", "okf_ingest_file"),
                                     ("viewer", "okf_ingest_url")])
def test_tool_allowlist_cannot_override_user_role(role, tool):
    from api.routes.mcp import _check_tool_permission, mcp_user_ctx, mcp_allowed_tools_ctx

    user_token = mcp_user_ctx.set({"id": "test", "role": role})
    allowed_token = mcp_allowed_tools_ctx.set(["__all__"])
    try:
        assert _check_tool_permission(tool) is not None
        assert _check_tool_permission("okf_list_wikis") is None
    finally:
        mcp_user_ctx.reset(user_token)
        mcp_allowed_tools_ctx.reset(allowed_token)


def test_generated_keys_render_valid_copy_buttons(client, auth_cookie):
    from html.parser import HTMLParser

    class Elements(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.meta_csrf = ""
            self.elements = {}
            self._current_id = None
            self._current_tag = None
            self._last_code_id = None
            self._current_button = None

        def handle_starttag(self, tag, attrs):
            attrs = dict(attrs)
            if tag == "meta" and attrs.get("name") == "csrf-token":
                self.meta_csrf = attrs.get("content", "")
            element_id = attrs.get("id")
            if element_id:
                self.elements[element_id] = {"tag": tag, "attrs": attrs, "text": "", "children": []}
                if tag == "code":
                    self._current_id = element_id
                    self._current_tag = tag
                    self._last_code_id = element_id
            elif self._last_code_id and tag == "button":
                button = {"tag": tag, "attrs": attrs, "text": ""}
                self.elements[self._last_code_id]["children"].append(button)
                self._current_button = button

        def handle_data(self, data):
            if self._current_button:
                self._current_button["text"] += data
            elif self._current_id:
                element = self.elements[self._current_id]
                element["text"] += data

        def handle_endtag(self, tag):
            if self._current_button and tag == "button":
                self._current_button = None
            if self._current_id and tag == self._current_tag:
                self._current_id = None
                self._current_tag = None

    client.cookies.update(auth_cookie)
    settings = client.get("/LLMWikiNG/settings?tab=mcp")
    assert settings.status_code == 200
    settings_document = Elements()
    settings_document.feed(settings.text)
    csrf_token = settings_document.meta_csrf
    assert csrf_token
    response = client.post(
        "/LLMWikiNG/settings?tab=mcp",
        data={"action": "generate_mcp_keys", "csrf_token": csrf_token},
    )
    assert response.status_code == 200
    document = Elements()
    document.feed(response.text)
    for key_id in ("gen-mcp-key", "gen-api-key"):
        code = document.elements[key_id]
        button = code["children"][0]
        assert button["attrs"].get("onclick") == f"copySnippetCode(this, '{key_id}')"
        assert button["text"].strip()
    for block in document.elements.values():
        if "data-template" not in block["attrs"]:
            continue
        snippet = json.loads(block["attrs"]["data-template"])
        server = next(iter(next(iter(snippet.values())).values()))
        assert server["url"] == "{MCP_URL}"
        assert "headers" in server


@pytest.mark.asyncio
async def test_real_sse_sdk_connection(sample_api_keys, monkeypatch):
    import asyncio
    import socket
    import threading

    import uvicorn
    from mcp import ClientSession
    from mcp.client.sse import sse_client
    from main import create_app
    from api.routes.mcp import _MCP_SDK_V2, mcp_server

    if not _MCP_SDK_V2:
        monkeypatch.setattr(mcp_server, "_session_manager", None)

    _, keys = sample_api_keys
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(), log_level="error", lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        async with asyncio.timeout(10):
            while not server.started:
                assert thread.is_alive(), "SSE test server exited before startup"
                await asyncio.sleep(0.01)
        headers = {"X-API-Key": keys["raw_key"], "X-MCP-Key": "test_mcp_key_2026"}
        async with asyncio.timeout(15):
            async with sse_client(f"http://127.0.0.1:{port}/LLMWikiNG/mcp/sse", headers=headers) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    assert {tool.name for tool in tools.tools} == ON_DEMAND_CORE_TOOLS
                    result = await session.call_tool("okf_list_wikis", {})
                    assert result.content
    finally:
        server.should_exit = True
        await asyncio.to_thread(thread.join, 5)
        listener.close()
        assert not thread.is_alive(), "SSE server failed to shut down"


@pytest.mark.parametrize("tool_name", REGISTERED_TOOLS)
def test_every_tool_dispatches_over_http(rpc_client, tmp_project, monkeypatch, tool_name):
    """Exercise all tool handlers; external commands are isolated stubs."""
    import inspect
    import subprocess
    from unittest.mock import AsyncMock

    import api.routes.mcp as mcp_mod
    import services.wiki as wiki_svc
    import services.tailscale as tailscale

    monkeypatch.setattr(mcp_mod, "request_sync_background", lambda *a, **k: None)
    monkeypatch.setattr(wiki_svc, "run_sync_async", AsyncMock(return_value={"matrix": True, "index": True}))
    monkeypatch.setattr(tailscale, "load_config", lambda: dict(tailscale.DEFAULTS))
    monkeypatch.setattr(tailscale, "save_config", lambda cfg: None)
    for operation in ("get_status", "setup_all", "apply_serve_funnel", "fetch_cert", "reset_funnel_serve"):
        monkeypatch.setattr(tailscale, operation, AsyncMock(return_value={"ok": True, "available": False}))
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a[0], 1, "", "isolated command"))

    values = {"name": "MCP isolated tool", "slug": "isolated-tool-page", "title": "MCP tool",
              "content": "Unique isolated tool regression content.", "wiki": "main",
              "username": "isolated-mcp-user", "password": "isolated-test-password",
              "query": "isolated", "text": "Isolated text ingest content", "filepath": str(tmp_project / "missing.epub"),
              "filename": "missing-source.txt", "key_id": "missing-key",
              "item_id": "missing-spot-check-item",
              "outcome": "supported",
              "claim_locator": "summary",
                  "claim": "The sample claim.", "reason": "The cited source may not support this claim.",
                  "review_id": "missing-review", "resolution": "The original supports a qualified version.",
                  "resolution_type": "qualified",
              "sources": [{"title": "Test source", "resource": "https://example.org/source"}],
                  "source_ids": ["test-source"],
              # Reserved loopback is rejected before any external network request.
              "url": "http://127.0.0.1/"}
    arguments = {name: values[name] for name, parameter in inspect.signature(getattr(mcp_mod, tool_name)).parameters.items()
                 if parameter.default is inspect.Parameter.empty}
    if tool_name == "okf_matrix_ingest":
        arguments = {"doc_id": "matrix-test", "content": "Matrix regression content"}
    if tool_name == "okf_call_tool":
        result = rpc(rpc_client, "tools/call", {"name": tool_name, "arguments": {
            "name": "okf_list_wikis", "arguments": {},
        }})
    else:
        result = call_discovered_tool(rpc_client, tool_name, arguments)
    assert not result.get("isError", result.get("is_error", False)), (tool_name, result)
    assert result.get("content"), tool_name
