"""FastAPI wiring for consent, profile, memory, export and account deletion (/me/...).
A thin wrapper around memory.py, which holds all the logic.

The core memory logic is unit-tested and the routes are exercised with FastAPI TestClient.
Browser and production deployment checks remain pending; see TEST_REPORT.md.
"""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

import memory
from api_auth import CFG, csrf_guard, current_user, get_conn


def no_store(response: Response):
    response.headers["Cache-Control"] = "no-store"      # health data must not be cached by browsers/proxies


router = APIRouter(prefix="/me", dependencies=[Depends(csrf_guard), Depends(no_store)])


def _fail(err: memory.HealthDataError):
    status, message = memory.error_to_http(err)
    return HTTPException(status_code=status, detail=message)


class ConsentIn(BaseModel):
    granted: bool
    version: Optional[str] = None


class ProfileIn(BaseModel):
    display_name: Optional[str] = None
    age_group: Optional[str] = None


class MemoryIn(BaseModel):                  # no "origin" field on purpose: users cannot mark items verified
    category: str
    value: str
    confidence: str = "certain"


class MemoryEdit(BaseModel):
    value: Optional[str] = None
    confidence: Optional[str] = None


class ApproveIn(BaseModel):
    confidence: str = "certain"


class DeleteAccountIn(BaseModel):
    password: str
    confirm: bool = False


# --- consent ---
@router.get("/consents")
def get_consents(user=Depends(current_user), conn=Depends(get_conn)):
    return {"consents": memory.consent_state(conn, user["id"])}


@router.put("/consents/{purpose}")
def put_consent(purpose: str, body: ConsentIn, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        return memory.set_consent(conn, user["id"], purpose, body.granted, body.version)
    except memory.HealthDataError as e:
        raise _fail(e)


# --- basic profile ---
@router.get("/profile")
def get_profile(user=Depends(current_user), conn=Depends(get_conn)):
    return memory.get_profile(conn, user["id"])


@router.put("/profile")
def put_profile(body: ProfileIn, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        return memory.set_profile(conn, user["id"], body.model_dump(exclude_unset=True))
    except memory.HealthDataError as e:
        raise _fail(e)


# --- memories ---
@router.get("/memories")
def list_memories(category: Optional[str] = None, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        return {"memories": memory.list_memories(conn, user["id"], category)}
    except memory.HealthDataError as e:
        raise _fail(e)


@router.post("/memories")
def create_memory(body: MemoryIn, response: Response, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        item, created = memory.add_memory(conn, user["id"], body.category, body.value, body.confidence)
    except memory.HealthDataError as e:
        raise _fail(e)
    response.status_code = 201 if created else 200
    return {"memory": item, "created": created}


@router.patch("/memories/{memory_id}")
def edit_memory(memory_id: str, body: MemoryEdit, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        return {"memory": memory.update_memory(conn, user["id"], memory_id, body.value, body.confidence)}
    except memory.HealthDataError as e:
        raise _fail(e)


@router.post("/memories/{memory_id}/reconfirm")
def reconfirm_memory(memory_id: str, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        return {"memory": memory.reconfirm_memory(conn, user["id"], memory_id)}
    except memory.HealthDataError as e:
        raise _fail(e)


@router.delete("/memories/{memory_id}")
def delete_memory(memory_id: str, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        memory.delete_memory(conn, user["id"], memory_id)
    except memory.HealthDataError as e:
        raise _fail(e)
    return {"ok": True}


# --- assistant suggestions the user can approve or reject ---
@router.get("/memory-proposals")
def list_proposals(user=Depends(current_user), conn=Depends(get_conn)):
    return {"proposals": memory.list_proposals(conn, user["id"])}


@router.post("/memory-proposals/{proposal_id}/approve")
def approve_proposal(proposal_id: str, body: ApproveIn = ApproveIn(), user=Depends(current_user),
                     conn=Depends(get_conn)):
    try:
        return {"memory": memory.approve_proposal(conn, user["id"], proposal_id, body.confidence)}
    except memory.HealthDataError as e:
        raise _fail(e)


@router.post("/memory-proposals/{proposal_id}/reject")
def reject_proposal(proposal_id: str, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        memory.reject_proposal(conn, user["id"], proposal_id)
    except memory.HealthDataError as e:
        raise _fail(e)
    return {"ok": True}


# --- export and account deletion ---
@router.get("/export")
def export_data(user=Depends(current_user), conn=Depends(get_conn)):
    try:
        data = memory.export_user_data(conn, user["id"])
    except memory.HealthDataError as e:
        raise _fail(e)
    return JSONResponse(content=data, headers={
        "Content-Disposition": 'attachment; filename="neuronox-export.json"',
        "Cache-Control": "no-store"})


@router.post("/account/delete")             # POST (not DELETE) so the password body survives proxies
def delete_account(body: DeleteAccountIn, response: Response, user=Depends(current_user), conn=Depends(get_conn)):
    if body.confirm is not True:
        raise _fail(memory.HealthDataError("confirm_required"))
    try:
        memory.delete_account(conn, user["id"], body.password, CFG)
    except memory.HealthDataError as e:
        raise _fail(e)
    response.delete_cookie(CFG.cookie_name, path="/")
    return {"ok": True}
