import hashlib
import math
import re
from pathlib import Path
from typing import Optional

import numpy as np
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.models import Department, Doctor, KnowledgeChunk, KnowledgeDocument

EMBED_DIM = 128


def extract_text_from_pdf(file_path: str | Path) -> str:
    reader = PdfReader(str(file_path))
    pages = []
    for page in reader.pages:
        txt = page.extract_text() or ""
        if txt.strip():
            pages.append(txt.strip())
    return "\n\n".join(pages)


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 80) -> list[str]:
    clean = re.sub(r"\s+", " ", text).strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]

    chunks = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + chunk_size)
        chunks.append(clean[start:end].strip())
        if end == len(clean):
            break
        start = max(0, end - overlap)
    return chunks


def compute_embedding(text: str) -> list[float]:
    """Deterministic lightweight semantic-hash embedding (word + trigram hashing)."""
    vec = np.zeros(EMBED_DIM, dtype=np.float32)
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if not tokens:
        return vec.tolist()

    for tok in tokens:
        h = int(hashlib.sha256(tok.encode("utf-8")).hexdigest(), 16)
        idx = h % EMBED_DIM
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign * 2.0

        # Add character trigrams for fuzzy/stem matching
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                th = int(hashlib.md5(tri.encode("utf-8")).hexdigest(), 16)
                vec[th % EMBED_DIM] += 0.5

    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec = vec / norm
    return [round(float(x), 6) for x in vec]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def index_knowledge_document(db: Session, doc: KnowledgeDocument) -> int:
    """Chunk and embed an approved KnowledgeDocument."""
    db.query(KnowledgeChunk).filter(KnowledgeChunk.document_id == doc.id).delete()
    if doc.status != "approved":
        doc.chunk_count = 0
        db.commit()
        return 0

    chunks = chunk_text(f"{doc.title} ({doc.category}). {doc.content_text}")
    for idx, content in enumerate(chunks):
        emb = compute_embedding(content)
        db.add(
            KnowledgeChunk(
                document_id=doc.id,
                chunk_index=idx,
                content=content,
                embedding=emb,
            )
        )
    doc.chunk_count = len(chunks)
    db.commit()
    return len(chunks)


STOPWORDS = {
    "what", "is", "are", "the", "a", "an", "of", "for", "to", "in", "on", "at",
    "do", "you", "we", "can", "i", "me", "my", "about", "tell", "give", "please", "how",
}


def search_knowledge_base(
    db: Session,
    query: str,
    top_k: int = 4,
    category: Optional[str] = None,
    min_score: float = 0.15,
) -> list[dict]:
    """Search approved knowledge base chunks using vector similarity + meaningful keyword boost."""
    q_emb = compute_embedding(query)
    raw_words = set(re.findall(r"[a-z0-9]+", query.lower()))
    q_words = {w for w in raw_words if w not in STOPWORDS} or raw_words

    sql = (
        db.query(KnowledgeChunk, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeChunk.document_id == KnowledgeDocument.id)
        .filter(KnowledgeDocument.status == "approved")
    )
    if category:
        sql = sql.filter(KnowledgeDocument.category == category)

    results = []
    for chunk, doc in sql.all():
        sim = _cosine_similarity(q_emb, chunk.embedding or [])
        c_words = set(re.findall(r"[a-z0-9]+", chunk.content.lower()))
        overlap_boost = (len(q_words & c_words) / max(1, len(q_words))) * 0.40
        score = sim + overlap_boost
        if score < min_score:
            continue
        results.append(
            {
                "document_id": doc.id,
                "title": doc.title,
                "category": doc.category,
                "content": chunk.content,
                "score": round(score, 4),
            }
        )

    results.sort(key=lambda x: x["score"], reverse=True)
    # Deduplicate identical content prefixes across chunks
    deduped: list[dict] = []
    seen_prefixes: set[str] = set()
    for item in results:
        prefix = item["content"][:120].lower()
        if prefix in seen_prefixes:
            continue
        seen_prefixes.add(prefix)
        deduped.append(item)
        if len(deduped) >= top_k:
            break
    return deduped


def sync_doctors_to_rag(db: Session, hospital_id: int) -> int:
    """Keep an approved RAG document synced with currently active doctors; inactive doctors are excluded."""
    active_docs = (
        db.query(Doctor)
        .filter(Doctor.hospital_id == hospital_id, Doctor.is_active.is_(True))
        .order_by(Doctor.name.asc())
        .all()
    )
    dept_map = {d.id: d.name for d in db.query(Department).all()}

    if active_docs:
        lines = [
            f"- {d.name} ({d.specialization}, {dept_map.get(d.department_id, 'General')}, {d.qualification}, "
            f"{d.experience_years} yrs exp) — Consultation Fee: ₹{int(d.consultation_fee)}, "
            f"Follow-up Fee: ₹{int(d.follow_up_fee)}, Slot: {d.appointment_duration_mins} mins."
            for d in active_docs
        ]
        content = "Active Doctors & Consultation Fees:\n" + "\n".join(lines)
    else:
        content = "No active doctors are currently listed."

    kb_doc = (
        db.query(KnowledgeDocument)
        .filter(
            KnowledgeDocument.hospital_id == hospital_id,
            KnowledgeDocument.title == "Active Doctors & Consultation Fees Directory",
        )
        .first()
    )
    if not kb_doc:
        kb_doc = KnowledgeDocument(
            hospital_id=hospital_id,
            title="Active Doctors & Consultation Fees Directory",
            category="Doctors",
            source_type="system_sync",
            content_text=content,
            status="approved",
        )
        db.add(kb_doc)
        db.commit()
        db.refresh(kb_doc)
    else:
        kb_doc.content_text = content
        kb_doc.status = "approved"
        db.commit()

    return index_knowledge_document(db, kb_doc)
