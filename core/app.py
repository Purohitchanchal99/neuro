import json, os, uuid
import numpy as np
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
try:
    from sentence_transformers import SentenceTransformer
except ImportError:  # allow the safety/auth API to start without the optional RAG runtime
    SentenceTransformer = None
from safety import classify_message, response_for, SYSTEM_PROMPT, DISCLAIMER
from typing import Optional, Literal
from pydantic import Field
from clinical_governance import build_clinical_review, evidence_citations, DRAFT_NOTICE
from fastapi import Depends, HTTPException
import auth
import db
from api_auth import router as auth_router, current_user, csrf_guard, get_conn, install_error_handlers
from api_memory import router as memory_router
from api_feedback import router as feedback_router
import feedback as feedback_core
from privacy import log_event, sanitize_legacy_logs, install_logging_filter
from rag import DEFAULT_EMBEDDING_MODEL, RAGIndexError, load_index, retrieve as rag_retrieve
import vault
import memory
import patient_context
from intelligence import select_specialist, specialist_instructions
from llm_provider import generate as generate_llm, ModelProviderError
import knowledge_client
from citation_grounding import check_citation_grounding

MIN_SCORE = 0.78
EMBEDDING_MODEL = os.getenv("NEURONOX_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
# small bonus so official guidelines win over textbooks when both match
CATEGORY_BONUS = {"guidelines": 0.04, "mbbs": 0.02, "openstax": 0.0}  # e5 scores run high; tune this on real questions

app = FastAPI(title="Neuronox MVP")
app.include_router(auth_router)
app.include_router(memory_router)
app.include_router(feedback_router)
install_error_handlers(app)

# Redact non-metadata application/server log messages before serving requests.
install_logging_filter()

# Fail closed if encryption keys are missing; migrate legacy plaintext before serving requests.
_bootstrap_db = db.connect()
try:
    vault.migrate_plaintext(_bootstrap_db)
    sanitize_legacy_logs("logs.jsonl")
finally:
    _bootstrap_db.close()
vectors, chunks, index_manifest = load_index(expected_model=EMBEDDING_MODEL)
if vectors is not None and chunks:
    if SentenceTransformer is None:
        raise RuntimeError(
            "A Neuronox knowledge index exists, but sentence-transformers is not installed. "
            "Install requirements.txt before starting RAG."
        )
    embedder = SentenceTransformer(EMBEDDING_MODEL)
    dimension = getattr(embedder, "get_sentence_embedding_dimension", lambda: None)()
    if dimension is not None and int(dimension) != int(vectors.shape[1]):
        raise RAGIndexError("Loaded embedding model dimension does not match the knowledge index. Rebuild the index.")
else:
    # The app can still serve login and emergency safety flows without a built RAG index.
    embedder = None
bonus = np.array([CATEGORY_BONUS.get(c.get("category"), 0.0) for c in chunks], dtype=np.float32)


class Msg(BaseModel):
    # Never allow clients to inject system/developer messages through chat history.
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    history: list[Msg] = Field(default_factory=list, max_length=20)
    conversation_id: Optional[str] = None


def log(row):
    # Compatibility shim: only whitelisted metadata may reach disk.
    log_event(row.get("event", "chat_event"),
              safety_level=row.get("safety_level"),
              emergency=row.get("emergency"),
              source_count=row.get("source_count"),
              status=row.get("status"))


def retrieve(q, k=4):
    if knowledge_client.knowledge_api_url():
        try:
            docs, api_score = knowledge_client.search_knowledge(q, k=k)
            if docs:
                return docs, api_score if api_score >= 0 else 1.0
        except knowledge_client.KnowledgeAPIError:
            pass
    return rag_retrieve(q, vectors, chunks, embedder, bonus, k)


@app.post("/chat", dependencies=[Depends(csrf_guard)])
def chat(body: ChatIn, user=Depends(current_user), conn=Depends(get_conn)):
    cid = str(uuid.uuid4())
    if body.conversation_id:
        if auth.get_conversation(conn, user["id"], body.conversation_id) is None:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        conv_id = body.conversation_id
        auth.touch_conversation(conn, user["id"], conv_id)
    else:
        conv_id = auth.create_conversation(conn, user["id"])
    safety = classify_message(body.message)
    if safety.blocked:
        feedback_core.record_reply(conn, user["id"], conv_id, cid)
        log({"event": "emergency_reply", "emergency": True, "safety_level": safety.level, "source_count": 0})
        return {"id": cid, "reply": response_for(safety), "sources": [], "emergency": True,
                "safety_level": safety.level, "conversation_id": conv_id}

    specialist = select_specialist(body.message)
    # use recent history in the search so follow-ups like "2 din se" still retrieve well
    recent = " ".join(m.content for m in body.history[-4:] if m.role == "user")
    docs, score = retrieve((recent + " " + body.message).strip())
    if not docs:
        # Fail closed: never ask a general LLM to invent health guidance without retrieved sources.
        feedback_core.record_reply(conn, user["id"], conv_id, cid)
        log({"event": "rag_unavailable", "status": "not_ready", "source_count": 0})
        return {"id": cid,
                "reply": "Neuronox ka verified knowledge base abhi ready nahi hai. Isliye main abhi health guidance generate nahi kar sakta/sakti. Please baad mein try karein ya qualified doctor/dietitian se salah lein.\n\n" + DISCLAIMER,
                "sources": [], "emergency": False, "safety_level": "normal",
                "specialist": specialist.key, "patient_context_used": 0,
                "clinical_review": build_clinical_review([], 0.0, MIN_SCORE),
                "evidence_citations": [], "conversation_id": conv_id}
    patient_notes = patient_context.build_patient_context(conn, user["id"], specialist.key)
    memory_count = patient_context.count_patient_context_items(patient_notes)
    context = "\n---\n".join(
        f"[Source: {d.get('source_title', d['source'])}; citation: {d['source']}; "
        f"jurisdiction: {d.get('jurisdiction', 'unspecified')}; specialty: {d.get('specialty', 'unspecified')}; "
        f"reviewer: {d.get('reviewer') or 'not recorded'}; review date: {d.get('review_date') or 'not recorded'}]\n{d['text']}"
        for d in docs)
    weak = (not docs) or score < MIN_SCORE
    system = (SYSTEM_PROMPT + "\n\n" + specialist_instructions(specialist)
              + "\n\nPatient context:\n" + (patient_notes or "No consented current memory available.")
              + "\n\nVerified-source context (medical evidence):\n" + (context or "NONE"))
    if weak:
        system += "\n\nNote: context is weak. Do not guess. Ask follow-up questions and advise seeing a doctor."

    msgs = [{"role": "system", "content": system}]
    msgs += [m.model_dump() for m in body.history[-6:]]
    msgs.append({"role": "user", "content": body.message})
    try:
        reply = generate_llm(msgs, patient_context=patient_notes)
    except ModelProviderError:
        feedback_core.record_reply(conn, user["id"], conv_id, cid)
        log({"event": "llm_unavailable", "status": "error"})
        return {"id": cid, "reply": "Configured AI model provider se connect nahi ho paya. Provider settings aur service status check karein.", "sources": [],
                "specialist": specialist.key, "patient_context_used": memory_count,
            "clinical_review": build_clinical_review(docs, score, MIN_SCORE),
            "evidence_citations": evidence_citations(docs) if not weak else [],
            "conversation_id": conv_id}

    reply = DRAFT_NOTICE + "\n\n" + reply + "\n\n" + DISCLAIMER
    grounding = check_citation_grounding(reply, docs)
    sources = sorted({d["source"] for d in docs}) if not weak else []
    source_details = []
    if not weak:
        seen_sources = set()
        for d in docs:
            key = d.get("source_id") or d["source"]
            if key in seen_sources:
                continue
            seen_sources.add(key)
            source_details.append({k: d.get(k) for k in (
                "source_id", "source_title", "publisher", "jurisdiction", "specialty",
                "edition", "publication_date", "licence_name", "licence_url", "attribution", "reviewer",
                "review_date", "effective_date", "source_version") if d.get(k) is not None})
    feedback_core.record_reply(conn, user["id"], conv_id, cid)
    log({"event": "chat_reply", "source_count": len(sources), "status": "ok"})
    return {"id": cid, "reply": reply, "sources": sources, "source_details": source_details, "emergency": False, "specialist": specialist.key, "patient_context_used": memory_count,
            "clinical_review": build_clinical_review(docs, score, MIN_SCORE),
            "evidence_citations": evidence_citations(docs) if not weak else [],
            "citation_grounding": grounding if not weak else check_citation_grounding("", []),
            "conversation_id": conv_id}


app.mount("/", StaticFiles(directory="static", html=True), name="static")
