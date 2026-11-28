"""Your own preferences (card order, theme, report email). Every signed-in person has these."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import mailer, prefs
from ..deps import current_user

router = APIRouter()


class Value(BaseModel):
    value: Any = None


@router.get("")
def read(user=Depends(current_user)):
    return {**prefs.get_all(user["id"]), "email_enabled": mailer.enabled()}


@router.put("/{key}")
def write(key: str, body: Value, user=Depends(current_user)):
    if key not in prefs.CHECKS:
        raise HTTPException(status_code=404, detail="No such preference")
    try:
        return {"key": key, "value": prefs.put(user["id"], key, body.value)}
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
