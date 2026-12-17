from __future__ import annotations

import os
import shutil
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA_DIR = PROJECT_ROOT / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MUSICBOX_",
        env_file=str(PROJECT_ROOT / ".env"),
        extra="ignore",
    )

    app_name: str = "MusicBox"
    version: str = "0.1.0"

    # Storage paths
    data_dir: Path = DEFAULT_DATA_DIR
    db_filename: str = "musicbox.db"

    # Safety guard: Phase 1 & 2 strictly forbid QQ Music write tools.
    read_only_mode: bool = True

    # Server binding (localhost by default; LAN mode enabled in Phase 3)
    host: str = "127.0.0.1"
    port: int = 8000

    # qqmusic-mcp executable
    qqmusic_mcp_command: str = "qqmusic-mcp"
    qqmusic_mcp_timeout_sec: float = 120.0

    @property
    def db_path(self) -> Path:
        return self.data_dir / self.db_filename

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"

    def resolve_mcp_command(self) -> str:
        """Resolve qqmusic-mcp executable path, including uv's default tool bin dir."""
        if Path(self.qqmusic_mcp_command).is_file():
            return self.qqmusic_mcp_command

        found = shutil.which(self.qqmusic_mcp_command)
        if found:
            return found

        # uv tool install on Windows places shims under %USERPROFILE%\.local\bin
        candidates = [
            Path.home() / ".local" / "bin" / "qqmusic-mcp.exe",
            Path.home() / ".local" / "bin" / "qqmusic-mcp",
        ]
        local_appdata = os.environ.get("LOCALAPPDATA")
        if local_appdata:
            candidates.append(Path(local_appdata) / "uv" / "tools" / "qqmusic-mcp" / "Scripts" / "qqmusic-mcp.exe")

        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)

        return self.qqmusic_mcp_command


settings = Settings()
