"""Serves the built web app (web/dist): public site and studio, or the admin hub."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parent / "web" / "dist"

# Listed one by one so unknown /api and other paths still return a proper 404.
SITE_PATHS = ["/", "/pricing", "/developers", "/login", "/studio", "/studio/{page:path}"]

_NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>Koda Voice</title>
<body style="font:16px system-ui;max-width:34rem;margin:15vh auto;padding:0 1.5rem;line-height:1.6">
<h1>The web app is not built yet</h1>
<p>In the VoxCPM folder, run <code>cd web && npm ci && npm run build</code>, then reload this page.</p>"""


def mount_web(app: FastAPI, page: str, paths: list) -> None:
    """Serve one HTML entry ("index.html" or "admin.html") at the given paths."""

    def serve():
        html = DIST / page
        if not html.is_file():
            return HTMLResponse(_NOT_BUILT, status_code=503)
        return FileResponse(html, media_type="text/html", headers={"Cache-Control": "no-cache"})

    for path in paths:
        app.add_api_route(path, serve, methods=["GET"], include_in_schema=False)
    app.mount("/assets", StaticFiles(directory=DIST / "assets", check_dir=False), name="assets")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(DIST / "favicon.svg", media_type="image/svg+xml")
