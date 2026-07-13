from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Inbox
from app.schemas import InboxCreate, InboxOut

router = APIRouter(prefix="/inboxes", tags=["inboxes"])


@router.post("", response_model=InboxOut)
def create_inbox(payload: InboxCreate, db: Session = Depends(get_db)) -> Inbox:
    inbox = Inbox(**payload.model_dump(), warmup_started_at=datetime.utcnow())
    db.add(inbox)
    db.commit()
    db.refresh(inbox)
    return inbox


@router.get("", response_model=list[InboxOut])
def list_inboxes(db: Session = Depends(get_db)) -> list[Inbox]:
    return db.query(Inbox).all()


@router.post("/{inbox_id}/pause", response_model=InboxOut)
def pause_inbox(inbox_id: str, reason: str = "manual pause", db: Session = Depends(get_db)) -> Inbox:
    inbox = db.get(Inbox, inbox_id)
    if inbox is None:
        raise HTTPException(status_code=404, detail="inbox not found")
    inbox.paused = True
    inbox.paused_reason = reason
    db.commit()
    db.refresh(inbox)
    return inbox


@router.post("/{inbox_id}/resume", response_model=InboxOut)
def resume_inbox(inbox_id: str, db: Session = Depends(get_db)) -> Inbox:
    inbox = db.get(Inbox, inbox_id)
    if inbox is None:
        raise HTTPException(status_code=404, detail="inbox not found")
    inbox.paused = False
    inbox.paused_reason = None
    inbox.consecutive_send_failures = 0
    db.commit()
    db.refresh(inbox)
    return inbox
