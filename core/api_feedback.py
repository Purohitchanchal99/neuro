"""Owner-scoped feedback API."""
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel

import feedback as feedback_core
from api_auth import csrf_guard, current_user, get_conn

router = APIRouter(dependencies=[Depends(csrf_guard)])


class FeedbackIn(BaseModel):
    id: str
    rating: str
    doctor_comment: str = ""


@router.post("/feedback")
def submit(body: FeedbackIn, user=Depends(current_user), conn=Depends(get_conn)):
    try:
        result = feedback_core.submit_feedback(conn, user["id"], body.id, body.rating, body.doctor_comment)
    except feedback_core.FeedbackError as exc:
        code = exc.args[0]
        status = 404 if code == "not_found" else (503 if code == "storage_unavailable" else 400)
        raise HTTPException(status_code=status, detail="Feedback could not be saved.")
    return {"ok": True, "feedback": result}


@router.get("/me/feedback")
def mine(response: Response, user=Depends(current_user), conn=Depends(get_conn)):
    response.headers["Cache-Control"] = "no-store"
    try:
        return {"feedback": feedback_core.list_feedback(conn, user["id"])}
    except Exception:
        raise HTTPException(status_code=503, detail="Feedback is temporarily unavailable.")


@router.delete("/me/feedback/{feedback_id}")
def delete(feedback_id: str, user=Depends(current_user), conn=Depends(get_conn)):
    if not feedback_core.delete_feedback(conn, user["id"], feedback_id):
        raise HTTPException(status_code=404, detail="Feedback not found.")
    return {"ok": True}
