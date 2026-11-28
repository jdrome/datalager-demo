"""The feedback survey. Any signed-in person can read it and send a response; only an administrator can download responses."""
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from .. import feedback
from ..audit import audit
from ..deps import current_user, require_admin

router = APIRouter()


class Submission(BaseModel):
    version: str
    answers: Any = None


@router.get("/survey")
def survey(user=Depends(current_user)):
    return {**feedback.survey_for(user["role"]), "last_sent_at": feedback.last_sent(user["id"])}


@router.post("")
def submit(body: Submission, user=Depends(current_user)):
    if body.version != feedback.SURVEY_VERSION:
        raise HTTPException(status_code=409, detail="The survey has changed since you opened it. Reload the page; your answers are kept.")
    try:
        answers = feedback.clean(body.answers, user["role"])
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    if feedback.too_many(user["id"]):
        raise HTTPException(status_code=429, detail="You have already sent feedback several times in the last hour. Please try again later.")
    row = feedback.save(user, answers)
    audit(user["id"], "feedback_submitted", {"response_id": row["id"], "survey_version": feedback.SURVEY_VERSION, "answered": len(answers)})
    return {"ok": True, "received_at": row["created_at"]}


@router.get("/export")
def export(user=Depends(require_admin)):
    audit(user["id"], "feedback_exported")
    return Response(
        content=feedback.export_csv(), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="datalager-feedback.csv"'},
    )
