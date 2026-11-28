"""Your own profile picture: view, replace, remove."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from .. import avatars
from ..audit import audit
from ..deps import current_user

router = APIRouter()


@router.get("/avatar")
def get_avatar(user=Depends(current_user)):
    found = avatars.get(user["id"])
    if not found:
        raise HTTPException(status_code=404, detail="No profile picture")
    content_type, data = found
    return Response(content=data, media_type=content_type)


@router.put("/avatar")
async def put_avatar(request: Request, user=Depends(current_user)):
    """The request body is the image itself (Content-Type image/jpeg, image/png or image/webp)."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > avatars.MAX_BYTES:
        raise HTTPException(status_code=413, detail="That picture is too large. Choose a smaller one.")
    data = await request.body()
    if len(data) > avatars.MAX_BYTES:
        raise HTTPException(status_code=413, detail="That picture is too large. Choose a smaller one.")
    content_type = avatars.sniff(data)
    if content_type is None:
        raise HTTPException(status_code=415, detail="Use a JPG, PNG or WebP picture.")
    await run_in_threadpool(avatars.save, user["id"], content_type, data)
    audit(user["id"], "avatar_changed")
    return {"avatar_version": await run_in_threadpool(avatars.version, user["id"])}


@router.delete("/avatar")
def delete_avatar(user=Depends(current_user)):
    avatars.remove(user["id"])
    audit(user["id"], "avatar_removed")
    return {"avatar_version": None}
