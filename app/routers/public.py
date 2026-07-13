"""Public, unauthenticated endpoints reachable from links inside sent
emails: unsubscribe, click tracking, open tracking. Hosted behind the
tracking domain (config.tracking_domain), not the sending domain.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Event, EventType, LeadState, Message
from app.services.suppression import add_suppression

router = APIRouter(tags=["public"])

TRANSPARENT_PIXEL = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b"
)


@router.get("/unsubscribe/{token}")
def unsubscribe(token: str, db: Session = Depends(get_db)) -> dict:
    message = db.query(Message).filter(Message.tracking_token == token).one_or_none()
    if message is None:
        return {"status": "unknown link"}

    add_suppression(db, message.lead.email, reason="unsubscribe (link click)", source="unsubscribe")
    message.lead.state = LeadState.SUPPRESSED
    from app.models import MessageState

    message.state = MessageState.UNSUBSCRIBED
    db.add(Event(message_id=message.id, lead_id=message.lead_id, event_type=EventType.UNSUBSCRIBE, payload={}))
    db.commit()
    return {"status": "unsubscribed"}


@router.get("/click/{token}")
def track_click(token: str, url: str, db: Session = Depends(get_db)) -> RedirectResponse:
    message = db.query(Message).filter(Message.tracking_token == token).one_or_none()
    if message is not None:
        db.add(Event(message_id=message.id, lead_id=message.lead_id, event_type=EventType.CLICK, payload={"url": url}))
        db.commit()
    return RedirectResponse(url)


@router.get("/open/{token}.png")
def track_open(token: str, db: Session = Depends(get_db)) -> Response:
    message = db.query(Message).filter(Message.tracking_token == token).one_or_none()
    if message is not None:
        db.add(Event(message_id=message.id, lead_id=message.lead_id, event_type=EventType.OPEN, payload={}))
        db.commit()
    return Response(content=TRANSPARENT_PIXEL, media_type="image/gif")
