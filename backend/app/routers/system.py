from __future__ import annotations

import hashlib
import re
import secrets
import socket
import subprocess
import sys
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.config import settings
from app.db.database import get_db
from app.db.models import AppSetting, utcnow
from app.services.scheduler import (
    auto_scheduler,
    load_schedule_config,
    save_schedule_config,
)


router = APIRouter(prefix="/api/system", tags=["system"])

_PIN_HASH_KEY = "security.lan_pin_hash"


def _hash_pin(pin: str) -> str:
    return hashlib.sha256(f"musicbox-pin:{pin}".encode("utf-8")).hexdigest()


def get_lan_pin_hash(db: Session) -> str:
    row = db.get(AppSetting, _PIN_HASH_KEY)
    return row.value if row is not None else ""


def verify_lan_pin(db: Session, provided_pin: str | None) -> bool:
    stored = get_lan_pin_hash(db)
    if not stored:
        return True
    if not provided_pin:
        return False
    return secrets.compare_digest(stored, _hash_pin(provided_pin.strip()))


_IPV4_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")


def _ip_priority(ip: str) -> tuple[int, str]:
    """Prioritize standard private LAN ranges (192.168/10/172.16-31) over VPN/TUN virtual adapters."""
    if ip.startswith("192.168."):
        return (0, ip)
    if ip.startswith("10."):
        return (1, ip)
    if ip.startswith("172."):
        parts = ip.split(".")
        if len(parts) == 4 and parts[1].isdigit() and 16 <= int(parts[1]) <= 31:
            return (2, ip)
    return (9, ip)


def _is_usable_ipv4(ip: str) -> bool:
    if ip.startswith("127.") or ip.startswith("169.254.") or ip == "0.0.0.0":
        return False
    parts = ip.split(".")
    if len(parts) != 4:
        return False
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return False
    if any(n < 0 or n > 255 for n in nums):
        return False
    # Exclude subnet masks (255.x.x.x) and broadcast addresses (x.x.x.255)
    if nums[0] == 255 or nums[3] in (0, 255):
        return False
    return True


def _detect_lan_ipv4s() -> list[str]:
    ips: list[str] = []

    # On Windows, parse `ipconfig` so real Wi-Fi/Ethernet LAN IPs are found even when Clash/TUN hijacks default route
    if sys.platform == "win32":
        try:
            proc = subprocess.run(
                ["ipconfig"],
                capture_output=True,
                timeout=3,
            )
            raw = proc.stdout.decode("gbk", errors="ignore")
            for line in raw.splitlines():
                if "IPv4" not in line and "IP Address" not in line:
                    continue
                for match in _IPV4_RE.findall(line):
                    if _is_usable_ipv4(match) and match not in ips:
                        ips.append(match)
        except Exception:
            pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if _is_usable_ipv4(ip) and ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if _is_usable_ipv4(ip) and ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    ips.sort(key=_ip_priority)
    # If real private LAN IPs exist, put them first and omit Clash/TUN fake IPs (198.18.x.x / 28.0.0.1)
    private_lan = [ip for ip in ips if _ip_priority(ip)[0] < 9]
    if private_lan:
        others = [ip for ip in ips if _ip_priority(ip)[0] >= 9 and not ip.startswith(("28.0.", "198.18."))]
        return private_lan + others
    return ips


class ScheduleUpdateRequest(BaseModel):
    enabled: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=15, le=10080)
    auto_enrich: bool | None = None
    auto_sync_smart_playlists: bool | None = None


class PinUpdateRequest(BaseModel):
    pin: str | None = Field(default=None, min_length=4, max_length=32)
    clear_pin: bool = False


class PinVerifyRequest(BaseModel):
    pin: str


@router.get("/schedule")
def get_schedule(db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = load_schedule_config(db)
    return {
        **cfg,
        "running_pipeline": auto_scheduler.running_pipeline,
        "last_run_at": auto_scheduler.last_run_at,
        "last_summary": auto_scheduler.last_summary,
    }


@router.put("/schedule")
def update_schedule(req: ScheduleUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    cfg = save_schedule_config(db, req.model_dump(exclude_none=True))
    return {
        **cfg,
        "running_pipeline": auto_scheduler.running_pipeline,
        "last_run_at": auto_scheduler.last_run_at,
        "last_summary": auto_scheduler.last_summary,
    }


@router.post("/schedule/run-now")
async def run_schedule_now() -> dict[str, Any]:
    try:
        return await auto_scheduler.run_pipeline_once()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"自动同步流水线执行失败: {exc}") from exc


@router.get("/network")
def get_network_info(db: Session = Depends(get_db)) -> dict[str, Any]:
    lan_ips = _detect_lan_ipv4s()
    pin_enabled = bool(get_lan_pin_hash(db))
    return {
        "port": settings.port,
        "lan_ips": lan_ips,
        "lan_urls": [f"http://{ip}:{settings.port}" for ip in lan_ips],
        "pin_enabled": pin_enabled,
        "lan_script": "scripts/start_lan.bat",
    }


@router.put("/security/pin")
def set_lan_pin(req: PinUpdateRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = db.get(AppSetting, _PIN_HASH_KEY)
    if req.clear_pin:
        if row is not None:
            row.value = ""
            row.updated_at = utcnow()
        db.commit()
        return {"pin_enabled": False}

    if not req.pin or len(req.pin.strip()) < 4:
        raise HTTPException(status_code=400, detail="访问口令至少需要 4 位字符。")

    hashed = _hash_pin(req.pin.strip())
    if row is None:
        db.add(AppSetting(key=_PIN_HASH_KEY, value=hashed, is_secret=True))
    else:
        row.value = hashed
        row.is_secret = True
        row.updated_at = utcnow()
    db.commit()
    return {"pin_enabled": True}


@router.post("/security/verify-pin")
def check_lan_pin(req: PinVerifyRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    if not verify_lan_pin(db, req.pin):
        raise HTTPException(status_code=401, detail="访问口令不正确")
    return {"ok": True}
