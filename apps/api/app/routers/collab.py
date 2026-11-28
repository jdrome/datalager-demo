"""Project collaboration on a ticket: this app's own status and work notes (see collab.py).

These are the only ticket-related things a person can change, and they live in this app's own tables.
The ServiceNow ticket itself is never changed."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import collab
from ..audit import audit
from ..deps import require_page
from ..ratelimit import FailureLimiter
from .tickets import _find

router = APIRouter()
_writes = FailureLimiter(60, 600)  # 60 saves per person every 10 minutes is far above normal use


def clear_limits():
    _writes.clear()


class SaveBody(BaseModel):
    collaboration_status: Optional[str] = Field(default=None, max_length=40)
    note: str = Field(default="", max_length=collab.MAX_NOTE)


@router.get("/{number}/collaboration")
def read(number: str, user=Depends(require_page("tickets"))):
    found = _find(number, user)  # 404 for a ticket this person may not see
    return collab.get(found["ticket_number"], user)


@router.post("/{number}/collaboration")
def save(number: str, body: SaveBody, user=Depends(require_page("tickets"))):
    found = _find(number, user)
    status, note = body.collaboration_status, body.note.strip()
    if status is not None and status not in collab.STATUSES:
        raise HTTPException(status_code=422, detail=f"collaboration_status must be one of: {', '.join(collab.STATUSES)}")
    if status is None and not note:
        raise HTTPException(status_code=422, detail="Write a note or choose a collaboration status first.")
    key = f"user:{user['id']}"
    if _writes.blocked(key):
        raise HTTPException(status_code=429, detail="That is a lot of saves in a short time. Try again in a few minutes.")
    _writes.record(key)
    result = collab.save(found["ticket_number"], user, status, note)
    if not result["status_changed"] and not result["note_added"]:
        raise HTTPException(status_code=422, detail="Nothing changed: that is already the collaboration status.")
    # The log records that something was saved, never the note text.
    audit(user["id"], "collaboration_saved", {
        "ticket": found["ticket_number"], "note_added": result["note_added"],
        "collaboration_status": status if result["status_changed"] else None,
    })
    return {**collab.get(found["ticket_number"], user), **result}


class NoteBody(BaseModel):
    note: str = Field(min_length=1, max_length=collab.MAX_NOTE)


def _own_note(number: str, note_id: int, user):
    """The ticket and the note, or the right refusal: 404 for a ticket this person may not see or a note that is
    not on it, 403 for somebody else's note (unless the person is an admin)."""
    found = _find(number, user)
    note = collab.find_note(found["ticket_number"], note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="That note was not found on this ticket.")
    if not collab.may_change(user, note["author_id"]):
        raise HTTPException(status_code=403, detail="Only the person who wrote a note, or an admin, can change it.")
    key = f"user:{user['id']}"
    if _writes.blocked(key):
        raise HTTPException(status_code=429, detail="That is a lot of changes in a short time. Try again in a few minutes.")
    _writes.record(key)
    return found["ticket_number"], note


@router.put("/{number}/collaboration/notes/{note_id}")
def edit_note(number: str, note_id: int, body: NoteBody, user=Depends(require_page("tickets"))):
    text = body.note.strip()
    if not text:
        raise HTTPException(status_code=422, detail="A note cannot be empty. Delete it instead.")
    ticket_number, note = _own_note(number, note_id, user)
    if not note["body"]:
        raise HTTPException(status_code=422, detail="This entry only records a status change, so there is no text to edit.")
    if text != note["body"] and not collab.edit_note(ticket_number, note_id, user, text):
        raise HTTPException(status_code=403, detail="Only the person who wrote a note, or an admin, can change it.")
    audit(user["id"], "collaboration_note_edited", {"ticket": ticket_number, "note": note_id, "own_note": note["author_id"] == user["id"]})
    return collab.get(ticket_number, user)


@router.delete("/{number}/collaboration/notes/{note_id}")
def delete_note(number: str, note_id: int, user=Depends(require_page("tickets"))):
    ticket_number, note = _own_note(number, note_id, user)
    if not collab.delete_note(ticket_number, note_id, user):
        raise HTTPException(status_code=403, detail="Only the person who wrote a note, or an admin, can delete it.")
    audit(user["id"], "collaboration_note_deleted", {"ticket": ticket_number, "note": note_id, "own_note": note["author_id"] == user["id"]})
    return collab.get(ticket_number, user)
