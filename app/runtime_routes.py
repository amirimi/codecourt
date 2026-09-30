"""The pinned runtime files and the sandboxed runner frame, served with the headers their guarantees rest on."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from app.runtime import frame_document, frame_policy, pinned_runtime, runtime_files


RUNTIME_DIST = Path(__file__).parent.parent / "frontend" / "dist" / "runtime"
IMMUTABLE = "public, max-age=31536000, immutable"
MEDIA_TYPES = {
    ".js": "text/javascript",
    ".mjs": "text/javascript",
    ".wasm": "application/wasm",
    ".zip": "application/zip",
    ".json": "application/json",
}

router = APIRouter(include_in_schema=False)


def missing_build(what: str) -> HTTPException:
    return HTTPException(status_code=503, detail=f"The {what} is missing. Run `npm run build` in frontend/.")


@router.get("/runtime/frame.html")
def runtime_frame() -> HTMLResponse:
    """An opaque-origin page with no network, whose only script is the one the policy names by hash."""
    path = RUNTIME_DIST / "frame.js"
    if not path.is_file():
        raise missing_build("runtime frame")
    script = path.read_text()
    return HTMLResponse(
        frame_document(script),
        headers={
            "Content-Security-Policy": frame_policy(script),
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/runtime/pyodide/{version}/{name}")
def runtime_file(version: str, name: str, request: Request) -> FileResponse:
    """One pinned runtime file, compressed when the browser accepts it, and cached for as long as it can be."""
    if version != pinned_runtime().version or name not in runtime_files():
        raise HTTPException(status_code=404, detail="Not found")
    path = RUNTIME_DIST / "pyodide" / version / name
    media_type = MEDIA_TYPES[Path(name).suffix]
    headers = {"Cache-Control": IMMUTABLE, "Vary": "Accept-Encoding", "X-Content-Type-Options": "nosniff"}
    compressed = path.with_name(f"{name}.gz")
    if "gzip" in request.headers.get("accept-encoding", "") and compressed.is_file():
        return FileResponse(compressed, media_type=media_type, headers={**headers, "Content-Encoding": "gzip"})
    if not path.is_file():
        raise missing_build("runtime")
    return FileResponse(path, media_type=media_type, headers=headers)
