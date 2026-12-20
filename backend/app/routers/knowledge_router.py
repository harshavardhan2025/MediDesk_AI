import shutil
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Hospital, KnowledgeDocument, StaffUser
from app.schemas import KnowledgeDocCreate
from app.security import get_current_staff, record_audit_log, require_roles
from app.services.rag import extract_text_from_pdf, index_knowledge_document, search_knowledge_base
from app.ws import ws_manager

ALLOWED_KB_EXTS = {".pdf", ".txt", ".md"}
ALLOWED_KB_STATUSES = {"approved", "draft", "archived", "pending"}

router = APIRouter(prefix="/api/knowledge", tags=["AI Knowledge Base (RAG)"])


@router.get("/public")
def list_public_knowledge(db: Session = Depends(get_db)):
    """Return approved hospital policies, insurance, facilities & FAQs for the public website (no drafts or system_sync)."""
    docs = (
        db.query(KnowledgeDocument)
        .filter(
            KnowledgeDocument.status == "approved",
            KnowledgeDocument.source_type != "system_sync",
        )
        .order_by(KnowledgeDocument.category.asc(), KnowledgeDocument.updated_at.desc())
        .all()
    )
    return [
        {
            "id": d.id,
            "title": d.title,
            "category": d.category,
            "content_text": d.content_text,
            "updated_at": d.updated_at,
        }
        for d in docs
    ]


@router.get("")
def list_documents(db: Session = Depends(get_db), _staff: StaffUser = Depends(get_current_staff)):
    docs = db.query(KnowledgeDocument).order_by(KnowledgeDocument.updated_at.desc()).all()
    return [
        {
            "id": d.id,
            "title": d.title,
            "category": d.category,
            "source_type": d.source_type,
            "content_text": d.content_text,
            "status": d.status,
            "chunk_count": d.chunk_count,
            "updated_at": d.updated_at,
        }
        for d in docs
    ]


@router.post("")
def create_knowledge_doc(
    payload: KnowledgeDocCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    hospital = db.query(Hospital).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not configured")
    doc = KnowledgeDocument(
        hospital_id=hospital.id,
        title=payload.title.strip(),
        category=payload.category,
        source_type="manual",
        content_text=payload.content_text.strip(),
        status=payload.status,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    chunks = index_knowledge_document(db, doc)
    record_audit_log(db, "knowledge_doc_created", "knowledge_document", str(doc.id), staff.id, {"chunks": chunks})
    db.commit()
    ws_manager.broadcast_sync("knowledge_updated", {"id": doc.id})
    return {"id": doc.id, "title": doc.title, "chunk_count": chunks, "status": doc.status}


@router.post("/upload")
def upload_knowledge_file(
    title: str = Form(...),
    category: str = Form("Policy"),
    status: str = Form("approved"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    hospital = db.query(Hospital).first()
    if not hospital:
        raise HTTPException(status_code=404, detail="Hospital not configured")

    settings = get_settings()
    filename = Path(file.filename or "document.txt").name
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_KB_EXTS:
        raise HTTPException(status_code=400, detail="Unsupported file type. Upload a .pdf, .txt, or .md file.")
    dest = Path(settings.UPLOAD_DIR) / f"kb_{uuid.uuid4().hex[:8]}_{filename}"
    with dest.open("wb") as buffer:
        shutil.copyfileobj(file.file, buffer)

    if ext == ".pdf":
        text = extract_text_from_pdf(dest)
        source_type = "pdf"
    else:
        text = dest.read_text(encoding="utf-8", errors="ignore")
        source_type = "text"

    doc = KnowledgeDocument(
        hospital_id=hospital.id,
        title=title.strip(),
        category=category,
        source_type=source_type,
        file_path=str(dest),
        content_text=text,
        status=status if status in ALLOWED_KB_STATUSES else "approved",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    chunks = index_knowledge_document(db, doc)
    record_audit_log(db, "knowledge_doc_uploaded", "knowledge_document", str(doc.id), staff.id, {"chunks": chunks})
    db.commit()
    ws_manager.broadcast_sync("knowledge_updated", {"id": doc.id})
    return {"id": doc.id, "title": doc.title, "chunk_count": chunks, "status": doc.status}


@router.put("/{doc_id}")
def update_knowledge_doc(
    doc_id: int,
    payload: KnowledgeDocCreate,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    doc = db.query(KnowledgeDocument).filter(KnowledgeDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    doc.title = payload.title.strip()
    doc.category = payload.category
    doc.content_text = payload.content_text.strip()
    doc.status = payload.status
    chunks = index_knowledge_document(db, doc)
    record_audit_log(db, "knowledge_doc_updated", "knowledge_document", str(doc.id), staff.id, {"chunks": chunks})
    db.commit()
    ws_manager.broadcast_sync("knowledge_updated", {"id": doc.id})
    return {"id": doc.id, "title": doc.title, "chunk_count": chunks, "status": doc.status}


@router.patch("/{doc_id}/status")
def update_doc_status(
    doc_id: int,
    status: str = Query(...),
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    doc = db.query(KnowledgeDocument).filter(KnowledgeDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if status not in ALLOWED_KB_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status '{status}'.")
    doc.status = status
    chunks = index_knowledge_document(db, doc)
    record_audit_log(db, "knowledge_doc_status", "knowledge_document", str(doc.id), staff.id, {"status": status, "chunks": chunks})
    db.commit()
    ws_manager.broadcast_sync("knowledge_updated", {"id": doc.id})
    return {"id": doc.id, "status": doc.status, "chunk_count": chunks}


@router.delete("/{doc_id}")
def delete_doc(
    doc_id: int,
    db: Session = Depends(get_db),
    staff: StaffUser = Depends(require_roles("admin")),
):
    doc = db.query(KnowledgeDocument).filter(KnowledgeDocument.id == doc_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    file_path = doc.file_path
    db.delete(doc)
    record_audit_log(db, "knowledge_doc_deleted", "knowledge_document", str(doc_id), staff.id)
    db.commit()
    if file_path:
        try:
            p = Path(file_path)
            if p.is_file():
                p.unlink()
        except OSError:
            pass
    ws_manager.broadcast_sync("knowledge_updated", {"id": doc_id})
    return {"message": "Document deleted"}


@router.get("/search")
def test_rag_search(
    q: str = Query(..., min_length=2),
    category: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    return {"query": q, "results": search_knowledge_base(db, q, top_k=4, category=category)}
