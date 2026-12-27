"""Tests for the minimal_core 8-tool MCP key preset across API, MCP, and Web UI (Issue #4)."""

import sys


def test_minimal_core_group_and_normalization():
    from core.config import MCP_TOOL_GROUPS, normalize_mcp_tool_group

    assert sys._is_gil_enabled() is False
    assert "minimal_core" in MCP_TOOL_GROUPS
    group = MCP_TOOL_GROUPS["minimal_core"]
    assert group.get("recommended_default") is True
    tools = set(group["tools"])
    assert len(tools) == 8
    assert {
        "okf_matrix_search", "okf_search", "okf_read_concept", "okf_write_concept",
        "okf_context_pack", "okf_audit_sources", "okf_discover_tools", "okf_call_tool",
    } == tools
    assert normalize_mcp_tool_group("minimal-core") == "minimal_core"
    assert normalize_mcp_tool_group("minimal_core") == "minimal_core"


def test_api_tool_groups_and_mcp_key_creation(client, sample_api_keys):
    headers = {"X-API-Key": sample_api_keys[1]["raw_key"]}
    groups_resp = client.get("/LLMWikiNG/api/v1/mcp-keys/tool-groups", headers=headers)
    assert groups_resp.status_code == 200
    groups_data = groups_resp.json()
    assert groups_data["default_preset"] == "minimal_core"
    assert groups_data["tool_groups"]["minimal_core"]["recommended_default"] is True

    for alias in ("minimal-core", "minimal_core"):
        resp = client.post(
            "/LLMWikiNG/api/v1/mcp-keys",
            headers=headers,
            json={"name": f"local-llm-{alias}", "tool_groups": [alias]},
        )
        assert resp.status_code == 201
        assert set(resp.json()["allowed_tools"]) == set(groups_data["tool_groups"]["minimal_core"]["tools"])


def test_api_update_mcp_key_to_minimal_core(client, sample_api_keys):
    headers = {"X-API-Key": sample_api_keys[1]["raw_key"]}
    created = client.post(
        "/LLMWikiNG/api/v1/mcp-keys",
        headers=headers,
        json={"name": "update-target", "tool_groups": ["wiki_read"]},
    )
    assert created.status_code == 201
    key_id = created.json()["id"]
    updated = client.put(
        f"/LLMWikiNG/api/v1/mcp-keys/{key_id}",
        headers=headers,
        json={"tool_groups": ["minimal-core"]},
    )
    assert updated.status_code == 200
    keys_list = client.get("/LLMWikiNG/api/v1/mcp-keys", headers=headers).json()["mcp_keys"]
    target = next(k for k in keys_list if k["id"] == key_id)
    assert len(target["allowed_tools"]) == 8
    assert "okf_discover_tools" in target["allowed_tools"]
    assert "okf_call_tool" in target["allowed_tools"]
