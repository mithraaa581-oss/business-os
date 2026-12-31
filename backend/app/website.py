"""Serves the built website next to the API, for hosts that give one address to one program."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from starlette.exceptions import HTTPException


def install(app: FastAPI, folder: Path) -> None:
    """Call this last: it answers every address the API doesn't."""
    root = folder.resolve()

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def website(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not Found")
        file = (root / path).resolve()
        if path and file.is_relative_to(root) and file.is_file():
            # Files in assets have a new name whenever they change.
            lasting = path.startswith("assets/")
            return FileResponse(file, headers={
                "Cache-Control": "public, max-age=31536000, immutable" if lasting else "no-cache"})
        if path.startswith("assets/"):
            raise HTTPException(404, "Not Found")
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
