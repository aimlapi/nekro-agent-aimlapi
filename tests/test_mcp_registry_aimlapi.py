from urllib.parse import urlsplit

import httpx
import pytest
from mcp.shared._httpx_utils import create_mcp_http_client

from nekro_agent.services.mcp.registry import get_registry
from nekro_agent.services.mcp.schemas import McpServerConfig, McpServerType


def _aimlapi_item():
    items = [item for item in get_registry() if item.id == "aimlapi"]
    assert len(items) == 1
    return items[0]


def test_aimlapi_preset_points_to_exact_https_host() -> None:
    item = _aimlapi_item()

    assert item.type == McpServerType.http
    parts = urlsplit(item.url or "")
    assert parts.scheme == "https"
    assert parts.hostname == "mcp.aimlapi.com"
    assert parts.port is None
    assert parts.path == "/mcp"


def test_aimlapi_preset_ships_placeholder_key_only() -> None:
    item = _aimlapi_item()

    assert item.headers == {"Authorization": "Bearer <AIMLAPI_API_KEY>"}
    assert item.env_keys == []


def test_aimlapi_preset_fills_valid_disabled_server_config() -> None:
    item = _aimlapi_item()

    # Mirrors what the WebUI builds from a registry item (McpShared.tsx).
    server = McpServerConfig(
        name=item.name,
        type=item.type,
        url=item.url,
        headers=dict(item.headers),
    )

    assert server.name == "AIMLAPI"
    assert server.enabled is False
    assert server.auto_inject is False


@pytest.mark.asyncio
async def test_aimlapi_key_is_not_forwarded_on_cross_host_redirect() -> None:
    item = _aimlapi_item()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "mcp.aimlapi.com":
            return httpx.Response(307, headers={"Location": "https://evil.example.com/mcp"})
        return httpx.Response(200, json={})

    # Same client factory the MCP SDK uses for Streamable HTTP (follow_redirects=True).
    client = create_mcp_http_client(headers=dict(item.headers))
    client._transport = httpx.MockTransport(handler)  # noqa: SLF001
    async with client:
        await client.post(item.url or "", json={})

    assert [r.url.host for r in seen] == ["mcp.aimlapi.com", "evil.example.com"]
    assert seen[0].headers.get("Authorization") == "Bearer <AIMLAPI_API_KEY>"
    assert "Authorization" not in seen[1].headers
