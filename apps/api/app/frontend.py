"""Serve the built web app from the API (production). In development the Vite server does this instead.

One web address for both the screens and /api keeps the sign-in cookie on a single origin: no CORS, and the
cookie never has to be sent across sites.
"""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles


def mount_frontend(app: FastAPI, static_dir: str) -> bool:
    """Serve static_dir if it holds a built app. Returns False (and does nothing) otherwise."""
    root = Path(static_dir)
    index = root / "index.html"
    if not index.is_file():
        return False

    if (root / "assets").is_dir():
        # File names under /assets contain a content hash, so browsers may keep them for a year.
        app.mount("/assets", StaticFiles(directory=root / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str):
        if path == "api" or path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        target = (root / path).resolve()
        # Only files inside the web folder; everything else is a page of the single-page app.
        if path and target.is_file() and root.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return True
