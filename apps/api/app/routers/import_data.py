"""Admin only: load a CSV export into the database. See docs/IMPORT.md."""
import logging
import os
import re
import tempfile

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from .. import importer
from ..audit import audit
from ..config import settings
from ..deps import require_page

router = APIRouter()
log = logging.getLogger("import")


def _clean_name(raw):
    """A file name safe to store and show: no path, no odd characters, at most 100 characters."""
    name = os.path.basename(raw or "").strip()
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name)[:100]
    return name or "upload.csv"


async def _save_upload(request: Request) -> str:
    """Stream the request body to a temporary file (never into memory), refusing oversized files."""
    limit = settings.import_max_mb * 1024 * 1024
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(status_code=413, detail=f"That file is larger than {settings.import_max_mb} MB.")
    handle = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
    size = 0
    try:
        async for chunk in request.stream():
            size += len(chunk)
            if size > limit:
                raise HTTPException(status_code=413, detail=f"That file is larger than {settings.import_max_mb} MB.")
            handle.write(chunk)
        handle.close()
        if size == 0:
            raise HTTPException(status_code=400, detail="The file is empty.")
        return handle.name
    except BaseException:
        handle.close()
        os.unlink(handle.name)
        raise


async def _process(table: str, request: Request, user, commit: bool):
    try:
        types = {t["id"] for t in await run_in_threadpool(importer.file_types)}
    except importer.ImportUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None
    if table not in types:
        raise HTTPException(status_code=404, detail="Unknown file type.")

    filename = _clean_name(request.headers.get("x-file-name"))
    path = await _save_upload(request)
    started = importer.now()
    action = "import_run" if commit else "import_check"
    try:
        summary = await run_in_threadpool(importer.run, table, path, commit, user["id"], filename)
    except importer.ImportProblem as error:
        audit(user["id"], action + "_failed", {"table": table, "reason": str(error)[:200]})
        if commit:
            await run_in_threadpool(importer.record_run, table, filename, None, started, "failed", str(error))
        raise HTTPException(status_code=400, detail=str(error)) from None
    except Exception as error:  # noqa: BLE001 - never show database text: it can contain record values
        log.exception("import failed")
        audit(user["id"], action + "_failed", {"table": table, "reason": type(error).__name__})
        if commit:
            await run_in_threadpool(importer.record_run, table, filename, None, started, "failed", type(error).__name__)
        raise HTTPException(
            status_code=500,
            detail="The import failed and nothing was changed. Check that the file is the export for the chosen file type.",
        ) from None
    finally:
        os.unlink(path)

    counts = {k: v for k, v in summary.items() if isinstance(v, int) and not isinstance(v, bool)}
    audit(user["id"], action, {"table": table, **counts})
    if commit:
        notes = ", ".join(f"{k}: {v}" for k, v in counts.items() if k in ("added", "changed", "unchanged", "removed"))
        await run_in_threadpool(importer.record_run, table, filename, summary, started, "ok", notes)
    summary["file_name"] = filename
    return summary


@router.get("/types")
def types(user=Depends(require_page("import"))):
    try:
        return {"types": importer.file_types(), "max_mb": settings.import_max_mb}
    except importer.ImportUnavailable as error:
        raise HTTPException(status_code=503, detail=str(error)) from None


@router.get("/history")
def history(user=Depends(require_page("import"))):
    return {"runs": importer.history()}


@router.post("/{table}/check")
async def check(table: str, request: Request, user=Depends(require_page("import"))):
    """Read the file and report what an import would do. Changes nothing."""
    return await _process(table, request, user, commit=False)


@router.post("/{table}")
async def import_file(table: str, request: Request, user=Depends(require_page("import"))):
    """Import the file (the request body is the CSV itself)."""
    return await _process(table, request, user, commit=True)
