"""GET /demo: a one-page client for POST /ask/stream (note 09). No framework, no build step.

The page holds no secrets: the user pastes an API key, kept in sessionStorage (gone when the tab closes). The CSP
allows only this origin's own script and style files, so even if answer text contained markup, nothing could run —
and the script renders model output with textContent, never innerHTML.
"""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

router = APIRouter(tags=["demo"], include_in_schema=False)

STATIC = Path(__file__).resolve().parent.parent / "static"
CSP = "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'"


@router.get("/demo")
async def demo_page() -> FileResponse:
    return FileResponse(STATIC / "demo.html", headers={"Content-Security-Policy": CSP})


@router.get("/demo/{name}")
async def demo_asset(name: str) -> FileResponse:
    files = {"demo.js": "text/javascript", "demo.css": "text/css"}  # allow-list: no path traversal possible
    if name not in files:
        raise HTTPException(404)
    return FileResponse(STATIC / name, media_type=files[name])
