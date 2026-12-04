"""Exercise the real MCP HTTP transport rather than only tool functions."""

import json

import pytest


@pytest.fixture()
def rpc_client(sample_api_keys):
    from fastapi.testclient import TestClient
    from main import create_app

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
    assert {tool["name"] for tool in tools} == {tool.name for tool in mcp_server._tool_manager.list_tools()}
    assert "okf_ingest_file" in {tool["name"] for tool in tools}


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
    read = rpc(rpc_client, "tools/call", {"name": "okf_read_concept", "arguments": {
        "wiki": "main", "slug": "transport-check",
    }})
    assert "Unique regression content" in str(read)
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
    assert "Invalid or protected" in str(result)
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
