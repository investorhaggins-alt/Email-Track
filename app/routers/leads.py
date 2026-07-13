import csv
import io

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Lead
from app.schemas import LeadOut
from app.services.suppression import add_suppression
from app.tasks.sourcing import import_from_csv_rows

router = APIRouter(prefix="/leads", tags=["leads"])


@router.post("/upload")
async def upload_csv(file: UploadFile, db: Session = Depends(get_db)) -> dict:
    if not file.filename.endswith(".csv"):
        raise HTTPException(status_code=400, detail="expected a .csv file")
    contents = (await file.read()).decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(contents))
    rows = list(reader)
    if not rows or "email" not in reader.fieldnames:
        raise HTTPException(status_code=400, detail="CSV must have an 'email' column")
    leads = import_from_csv_rows(db, rows)
    db.commit()
    return {"imported": len(leads), "skipped": len(rows) - len(leads)}


@router.get("", response_model=list[LeadOut])
def list_leads(state: str | None = None, db: Session = Depends(get_db)) -> list[Lead]:
    query = db.query(Lead)
    if state:
        query = query.filter(Lead.state == state)
    return query.order_by(Lead.created_at.desc()).limit(500).all()


@router.post("/{lead_id}/suppress")
def suppress_lead(lead_id: str, reason: str = "manual", db: Session = Depends(get_db)) -> dict:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise HTTPException(status_code=404, detail="lead not found")
    add_suppression(db, lead.email, reason=reason, source="manual")
    from app.models import LeadState

    lead.state = LeadState.SUPPRESSED
    db.commit()
    return {"status": "suppressed"}
