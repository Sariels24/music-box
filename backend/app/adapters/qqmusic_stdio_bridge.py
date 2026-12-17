"""Clean MCP stdio launcher for qqmusic-mcp v1.1.0.

Works around an upstream bug in qqmusic_organizer.cli._create_organizer() where
`asyncio.run(client.list_created_playlists())` binds httpx.AsyncClient to a
closed event loop before FastMCP starts its own stdio event loop.
"""
from __future__ import annotations

import asyncio
import sys

from qqmusic_organizer.organizer import Organizer
from qqmusic_organizer.qqmusic import QQMusicClient, parse_cookie
from qqmusic_organizer.server import build_mcp
from qqmusic_organizer.session_cache import load_cookie
from qqmusic_organizer.storage import Storage, default_data_dir


def main() -> int:
    cache_path = default_data_dir() / "session.dpapi"
    try:
        raw_cookie = load_cookie(cache_path)
    except Exception as exc:
        print(f"No valid DPAPI QQ Music session found at {cache_path}: {exc}", file=sys.stderr)
        return 2

    if not raw_cookie:
        print("QQ Music session is empty. Please run login_qqmusic.bat first.", file=sys.stderr)
        return 2

    parse_cookie(raw_cookie)
    client = QQMusicClient(raw_cookie)
    storage = Storage()
    storage.start_session()
    organizer = Organizer(client, storage)
    try:
        build_mcp(organizer).run(transport="stdio")
    finally:
        try:
            asyncio.run(client.close())
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
