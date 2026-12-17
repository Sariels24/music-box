from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import PROJECT_ROOT, settings
from app.db.database import SessionLocal, init_db
from app.routers.ai import router as ai_router
from app.routers.library import router as library_router
from app.routers.search import router as search_router
from app.routers.smart_playlists import router as smart_playlists_router
from app.routers.system import router as system_router, verify_lan_pin
from app.routers.tags_and_songs import router as tags_and_songs_router
from app.services.scheduler import auto_scheduler


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    auto_scheduler.start()
    try:
        yield
    finally:
        await auto_scheduler.stop()


def create_app() -> FastAPI:
    app = FastAPI(
        title=f"{settings.app_name} API",
        version=settings.version,
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def lan_pin_guard(request: Request, call_next):
        path = request.url.path
        client_host = request.client.host if request.client else "127.0.0.1"
        is_local = client_host in ("127.0.0.1", "::1", "localhost", "testclient")
        if (
            not is_local
            and path.startswith("/api/")
            and path not in ("/api/health", "/api/system/security/verify-pin")
        ):
            provided = request.headers.get("X-MusicBox-Pin")
            with SessionLocal() as db:
                if not verify_lan_pin(db, provided):
                    return JSONResponse(
                        status_code=401,
                        content={"detail": "局域网访问需要输入 MusicBox 访问口令 (PIN)"},
                    )
        return await call_next(request)

    app.include_router(library_router)
    app.include_router(tags_and_songs_router)
    app.include_router(ai_router)
    app.include_router(smart_playlists_router)
    app.include_router(search_router)
    app.include_router(system_router)

    # Serve built React frontend on the same port (single-port local & LAN usage)
    dist_dir = PROJECT_ROOT / "frontend" / "dist"
    assets_dir = dist_dir / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        candidate = dist_dir / full_path
        if full_path and candidate.is_file():
            return FileResponse(str(candidate))
        index_html = dist_dir / "index.html"
        if index_html.is_file():
            return FileResponse(str(index_html))
        return {"app": settings.app_name, "hint": "Frontend not built yet. Run npm run build in frontend/."}

    return app


app = create_app()
