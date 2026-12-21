import os
import json
import re
from typing import List, Dict, Any, Optional

from src.quant.guardrails_service import FinancialGuardrailEngine

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CORPUS_PATH = os.path.join(PROJECT_ROOT, "data", "knowledge_base", "financial_corpus.json")

_RESTRICTED_LEVELS = {"internal", "admin", "private", "confidential", "restricted"}
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SECRET_RE = re.compile(r"\b(?:gsk_[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{20,})\b")

_embedding_model = None
_faiss_index = None
_corpus_docs: List[Dict[str, Any]] = []


def _load_corpus() -> List[Dict[str, Any]]:
    global _corpus_docs
    if not _corpus_docs and os.path.exists(CORPUS_PATH):
        try:
            with open(CORPUS_PATH, "r", encoding="utf-8") as f:
                _corpus_docs = json.load(f)
        except Exception as e:
            print("Error loading financial corpus:", e)
    return _corpus_docs


def _is_authorized(doc: Dict[str, Any], user_id: Optional[str], allowed_access_levels: Optional[set]) -> bool:
    """Enforce pre-prompt ACL filtering so confidential/internal docs never leak to consumers."""
    if doc.get("confidential") or doc.get("internal_only"):
        return False

    level = str(doc.get("access_level", "public")).strip().lower()
    if allowed_access_levels is not None:
        if level not in allowed_access_levels:
            return False
    elif level in _RESTRICTED_LEVELS:
        # Allow private docs only when explicitly owned by the requesting user_id
        owner = doc.get("owner_id") or doc.get("user_id")
        if not (user_id and owner and str(owner) == str(user_id)):
            return False

    return True


def _redact_chunk(text: str) -> str:
    """Scrub PII (PAN/Aadhaar/email) and API secrets from retrieved RAG content."""
    safe = FinancialGuardrailEngine.sanitize_and_mask_pii(text)
    safe = _EMAIL_RE.sub("[MASKED_EMAIL]", safe)
    safe = _SECRET_RE.sub("[MASKED_SECRET]", safe)
    return safe


def _sanitize_doc(doc: Dict[str, Any], score: Optional[float], mode: str) -> Dict[str, Any]:
    clean = dict(doc)
    clean["topic"] = _redact_chunk(str(clean.get("topic", "")))
    clean["content"] = _redact_chunk(str(clean.get("content", "")))
    if score is not None:
        clean["similarity_score"] = round(float(score), 4)
    clean["retrieval_mode"] = mode
    clean["acl_verified"] = True
    return clean


def _initialize_index():
    global _embedding_model, _faiss_index, _corpus_docs
    if _faiss_index is not None:
        return

    docs = _load_corpus()
    if not docs:
        return

    try:
        from sentence_transformers import SentenceTransformer
        import faiss

        # Fast, high-quality, lightweight 384-dimensional embedding model
        _embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
        texts = [f"{d['topic']}: {d['content']}" for d in docs]
        embeddings = _embedding_model.encode(texts, convert_to_numpy=True, normalize_embeddings=True)

        dimension = embeddings.shape[1]
        _faiss_index = faiss.IndexFlatIP(dimension)  # Cosine similarity
        _faiss_index.add(embeddings)
    except Exception as e:
        print("Notice: Vector indexing initialization fallback:", e)


def search_knowledge_base(
    query: str,
    top_k: int = 2,
    user_id: Optional[str] = None,
    allowed_access_levels: Optional[set] = None,
) -> List[Dict[str, Any]]:
    """
    Production RAG retrieval with:
    1. Pre-prompt ACL / confidentiality filtering
    2. Over-fetching before ACL filtering so top_k authorized results are preserved
    3. PII & secret redaction on every retrieved chunk
    4. Retrieval mode & ACL verification metadata
    """
    docs = _load_corpus()
    if not docs:
        return []

    _initialize_index()

    if _faiss_index is not None and _embedding_model is not None:
        try:
            query_emb = _embedding_model.encode([query], convert_to_numpy=True, normalize_embeddings=True)
            fetch_k = min(len(docs), max(top_k * 4, top_k + 6))
            distances, indices = _faiss_index.search(query_emb, fetch_k)

            results = []
            for score, idx in zip(distances[0], indices[0]):
                if 0 <= idx < len(docs) and float(score) >= 0.28:
                    raw_doc = docs[idx]
                    if not _is_authorized(raw_doc, user_id, allowed_access_levels):
                        continue
                    results.append(_sanitize_doc(raw_doc, score, "faiss_cosine"))
                    if len(results) >= top_k:
                        break
            if results:
                return results
        except Exception as e:
            print("FAISS search notice:", e)

    # Keyword Overlap Fallback (also strictly ACL-filtered & PII-redacted)
    q_lower = query.lower()
    scored = []
    for d in docs:
        if not _is_authorized(d, user_id, allowed_access_levels):
            continue
        combined = f"{d.get('topic', '')} {d.get('content', '')}".lower()
        overlap = sum(1 for word in q_lower.split() if len(word) > 3 and word in combined)
        if overlap > 0:
            scored.append((overlap, d))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [_sanitize_doc(item[1], None, "keyword_fallback") for item in scored[:top_k]]
