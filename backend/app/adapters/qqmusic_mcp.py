from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import subprocess
from typing import Any, Protocol

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.config import settings


# Strict allowlist of QQ Music MCP tools permitted when read_only_mode is True.
READ_ONLY_TOOLS: frozenset[str] = frozenset(
    {
        "qqmusic_status",
        "qqmusic_list_playlists",
        "qqmusic_get_playlist",
        "qqmusic_export_liked",
        "qqmusic_get_export_summary",
        "qqmusic_get_export_page",
        "qqmusic_enrich_export_page",
        "qqmusic_get_song_detail",
        "qqmusic_get_lyrics",
        "qqmusic_search",
        "qqmusic_analyze_library",
        "qqmusic_find_duplicates",
        "qqmusic_find_empty_playlists",
        "qqmusic_find_unorganized_songs",
        "qqmusic_compare_playlists",
        "qqmusic_prepare_incremental_organization",
    }
)

# Hard safety guardrail: "我喜欢" (directory_id=201) is NEVER a valid write target.
FORBIDDEN_WRITE_DIR_IDS: frozenset[str] = frozenset({"201"})


class ReadOnlyGuardError(PermissionError):
    """Raised when a write tool is attempted while read_only_mode is enabled."""


class MCPToolError(RuntimeError):
    """Raised when an MCP tool call returns an error or invalid payload."""


class QQMusicAdapterProtocol(Protocol):
    read_only_mode: bool

    def has_local_session(self) -> bool: ...
    async def list_tools(self) -> list[dict[str, Any]]: ...
    async def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> Any: ...
    async def get_status(self) -> dict[str, Any]: ...
    async def list_playlists(self) -> Any: ...
    async def get_playlist(self, directory_id: str | int) -> Any: ...
    async def export_liked(self) -> dict[str, Any]: ...
    async def get_export_summary(self, export_id: str) -> dict[str, Any]: ...
    async def get_export_page(self, export_id: str, page: int = 1, page_size: int = 100) -> dict[str, Any]: ...
    async def enrich_export_page(
        self,
        export_id: str,
        page: int = 1,
        page_size: int = 20,
        include_lyrics: bool = False,
        force_refresh: bool = False,
    ) -> dict[str, Any]: ...
    async def get_song_detail(self, mid: str) -> dict[str, Any]: ...
    async def get_lyrics(self, mid: str) -> dict[str, Any]: ...
    async def search_songs(self, query: str, page: int = 1, page_size: int = 20) -> dict[str, Any]: ...
    async def analyze_library(self) -> dict[str, Any]: ...
    async def probe_write(self) -> dict[str, Any]: ...
    async def create_playlist(self, name: str) -> dict[str, Any]: ...
    async def add_songs(self, directory_id: int, songs: list[dict[str, Any]]) -> dict[str, Any]: ...
    async def remove_songs(self, directory_id: int, songs: list[dict[str, Any]]) -> dict[str, Any]: ...


def _parse_mcp_result(result: Any) -> Any:
    """Extract JSON or structured payload from an MCP CallToolResult."""
    if getattr(result, "isError", False):
        texts = [getattr(item, "text", str(item)) for item in getattr(result, "content", [])]
        raise MCPToolError("; ".join(texts) or "Unknown MCP tool error")

    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return structured

    content = getattr(result, "content", None) or []
    texts: list[str] = []
    for item in content:
        text = getattr(item, "text", None)
        if text is not None:
            texts.append(text)

    if not texts:
        return {}

    joined = "\n".join(texts).strip()
    try:
        return json.loads(joined)
    except json.JSONDecodeError:
        return {"raw_text": joined}


class QQMusicMCPAdapter:
    """Adapter communicating with local `qqmusic-mcp stdio` server with read-only guardrails."""

    def __init__(
        self,
        command: str | None = None,
        read_only_mode: bool | None = None,
        timeout_sec: float | None = None,
    ) -> None:
        self._command = command
        self.read_only_mode = settings.read_only_mode if read_only_mode is None else read_only_mode
        self.timeout_sec = settings.qqmusic_mcp_timeout_sec if timeout_sec is None else timeout_sec
        self._tool_schemas: dict[str, dict[str, Any]] | None = None

    @property
    def command(self) -> str:
        return self._command or settings.resolve_mcp_command()

    def has_local_session(self) -> bool:
        """Check if qqmusic-mcp's DPAPI login session file exists locally."""
        local_appdata = os.environ.get("LOCALAPPDATA")
        if not local_appdata:
            return False
        return (Path(local_appdata) / "QQMusicOrganizer" / "session.dpapi").is_file()

    def _assert_tool_allowed(self, tool_name: str, arguments: dict[str, Any] | None = None) -> None:
        if self.read_only_mode and tool_name not in READ_ONLY_TOOLS:
            raise ReadOnlyGuardError(
                f"Tool '{tool_name}' is blocked because MusicBox is running in read_only_mode."
            )
        if arguments:
            for key in ("directory_id", "dir_id", "target_directory_id", "playlist_id"):
                val = arguments.get(key)
                if val is not None and str(val) in FORBIDDEN_WRITE_DIR_IDS and tool_name not in READ_ONLY_TOOLS:
                    raise ReadOnlyGuardError(
                        "Write/delete operations on '我喜欢' (directory_id=201) are permanently forbidden."
                    )

    def _resolve_tool_python(self) -> str | None:
        """Find the Python interpreter inside uv's qqmusic-mcp tool venv if installed."""
        candidates: list[Path] = []
        for env_var in ("APPDATA", "LOCALAPPDATA"):
            base = os.environ.get(env_var)
            if base:
                candidates.append(Path(base) / "uv" / "tools" / "qqmusic-mcp" / "Scripts" / "python.exe")
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        return None

    @asynccontextmanager
    async def session(self):
        bridge_script = Path(__file__).with_name("qqmusic_stdio_bridge.py")
        tool_python = self._resolve_tool_python()
        if tool_python and bridge_script.is_file():
            server_params = StdioServerParameters(
                command=tool_python,
                args=[str(bridge_script)],
            )
        else:
            server_params = StdioServerParameters(
                command=self.command,
                args=["stdio"],
            )
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as client_session:
                await asyncio.wait_for(client_session.initialize(), timeout=self.timeout_sec)
                self._active_session = client_session
                try:
                    yield client_session
                finally:
                    self._active_session = None

    async def list_tools(self) -> list[dict[str, Any]]:
        async with self.session() as client_session:
            resp = await asyncio.wait_for(client_session.list_tools(), timeout=self.timeout_sec)
            tools = []
            for tool in resp.tools:
                tools.append(
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "inputSchema": tool.inputSchema,
                    }
                )
            return tools

    async def _call_in_session(
        self,
        client_session: ClientSession,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
    ) -> Any:
        self._assert_tool_allowed(tool_name, arguments)
        result = await asyncio.wait_for(
            client_session.call_tool(tool_name, arguments or {}),
            timeout=self.timeout_sec,
        )
        return _parse_mcp_result(result)

    async def call_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> Any:
        self._assert_tool_allowed(tool_name, arguments)
        active = getattr(self, "_active_session", None)
        if active is not None:
            return await self._call_in_session(active, tool_name, arguments)
        async with self.session() as client_session:
            return await self._call_in_session(client_session, tool_name, arguments)

    async def get_status(self) -> dict[str, Any]:
        return await self.call_tool("qqmusic_status")

    async def list_playlists(self) -> Any:
        return await self.call_tool("qqmusic_list_playlists")

    async def get_playlist(self, directory_id: str | int) -> Any:
        return await self.call_tool("qqmusic_get_playlist", {"directory_id": int(directory_id)})

    async def export_liked(self) -> dict[str, Any]:
        return await self.call_tool("qqmusic_export_liked")

    async def get_export_summary(self, export_id: str) -> dict[str, Any]:
        return await self.call_tool("qqmusic_get_export_summary", {"export_id": export_id})

    async def get_export_page(self, export_id: str, page: int = 1, page_size: int = 100) -> dict[str, Any]:
        return await self.call_tool(
            "qqmusic_get_export_page",
            {"export_id": export_id, "page": page, "page_size": page_size},
        )

    async def enrich_export_page(
        self,
        export_id: str,
        page: int = 1,
        page_size: int = 20,
        include_lyrics: bool = False,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        return await self.call_tool(
            "qqmusic_enrich_export_page",
            {
                "export_id": export_id,
                "page": page,
                "page_size": page_size,
                "include_lyrics": include_lyrics,
                "force_refresh": force_refresh,
            },
        )

    async def get_song_detail(self, mid: str) -> dict[str, Any]:
        return await self.call_tool("qqmusic_get_song_detail", {"mid": mid})

    async def get_lyrics(self, mid: str) -> dict[str, Any]:
        return await self.call_tool("qqmusic_get_lyrics", {"mid": mid})

    async def search_songs(self, query: str, page: int = 1, page_size: int = 20) -> dict[str, Any]:
        return await self.call_tool(
            "qqmusic_search",
            {"query": query, "page": page, "page_size": page_size},
        )

    async def analyze_library(self) -> dict[str, Any]:
        return await self.call_tool("qqmusic_analyze_library")

    async def probe_write(self) -> dict[str, Any]:
        return await self.call_tool("qqmusic_probe_write")

    async def create_playlist(self, name: str) -> dict[str, Any]:
        return await self.call_tool("qqmusic_create_playlist", {"name": name})

    async def add_songs(self, directory_id: int, songs: list[dict[str, Any]]) -> dict[str, Any]:
        return await self.call_tool(
            "qqmusic_add_songs",
            {"directory_id": int(directory_id), "songs": songs},
        )

    async def remove_songs(self, directory_id: int, songs: list[dict[str, Any]]) -> dict[str, Any]:
        return await self.call_tool(
            "qqmusic_remove_songs",
            {"directory_id": int(directory_id), "songs": songs},
        )

    async def trigger_login(self, force: bool = False, login_timeout: int = 600) -> dict[str, Any]:
        """Launch `qqmusic-mcp login` so user can scan QR code in isolated Chrome/Edge window."""
        cmd = [self.command, "login", "--login-timeout", str(login_timeout)]
        if force:
            cmd.append("--force")

        proc = await asyncio.to_thread(
            subprocess.run,
            cmd,
            capture_output=True,
            text=True,
            timeout=login_timeout + 30,
        )
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }
