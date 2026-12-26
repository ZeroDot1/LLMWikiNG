"""Tests for the minimal_core 8-tool MCP key preset (Issue #4)."""

import sys


def test_minimal_core_group_and_normalization():
    from core.config import MCP_TOOL_GROUPS, normalize_mcp_tool_group

    assert sys._is_gil_enabled() is False
    assert "minimal_core" in MCP_TOOL_GROUPS
    group = MCP_TOOL_GROUPS["minimal_core"]
    assert group.get("recommended_default") is True
    tools = set(group["tools"])
    assert len(tools) == 8
    assert {"okf_matrix_search", "okf_search", "okf_read_concept", "okf_write_concept",
            "okf_context_pack", "okf_audit_sources", "okf_discover_tools", "okf_call_tool"} == tools
    assert normalize_mcp_tool_group("minimal-core") == "minimal_core"
    assert normalize_mcp_tool_group("minimal_core") == "minimal_core"


def test_api_create_mcp_key_with_minimal_core_alias(client, sample_api_keys):
    resp = client.post(
        "/LLMWikiNG/api/v1/mcp-keys",
        headers={"X-API-Key": sample_api_keys[1]["raw_key"]},
        json={"name": "local-llm-minimal", "tool_groups": ["minimal-core"]},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert set(data["allowed_tools"]) == set(
        ["okf_matrix_search", "okf_search", "okf_read_concept", "okf_write_concept",
         "okf_context_pack", "okf_audit_sources", "okf_discover_tools", "okf_call_tool"]
    )
